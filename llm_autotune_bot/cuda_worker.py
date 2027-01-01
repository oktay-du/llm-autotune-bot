"""Isolated matrix worker. Only stdlib and the selected environment's torch."""

import json
import os
import statistics
import sys


def test(index, expected, measure):
    try:
        import torch
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"PyTorch is missing or cannot be loaded: {exc}") from exc
    if os.getenv("APP_CONTROL_V3_CUDA") == "1" and (str(torch.__version__) != "2.17.0.dev20261228+cu135" or torch.version.cuda != "13.5"):
        raise RuntimeError("The live PyTorch or CUDA build differs from the machine approval.")
    if not torch.version.cuda:
        raise RuntimeError("CPU-only PyTorch. This package has no CUDA support.")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA-enabled PyTorch is installed but the driver reports no usable GPU.")
    dev = torch.device("cuda", index)
    props = torch.cuda.get_device_properties(dev)
    actual = str(getattr(props, "uuid", "")).lower().removeprefix("gpu-")
    if not actual or actual != expected.lower().removeprefix("gpu-"):
        raise RuntimeError("GPU UUID mismatch. Check the GPU order.")
    with torch.cuda.device(dev), torch.inference_mode():
        sample = torch.ones((16, 16), device=dev, dtype=torch.float16)
        try:
            if torch.mm(sample, sample, out_dtype=torch.float32)[0, 0].item() != 16:
                raise RuntimeError("CUDA calculation failed.")
        except TypeError as exc:
            raise RuntimeError("PyTorch cannot return FP32 for FP16. Choose a newer CUDA profile.") from exc
    if not measure:
        return dict(torch=str(torch.__version__), cuda=torch.version.cuda, device=props.name, verified=True)
    return benchmark(torch, dev)


def benchmark(torch, dev):
    mat = torch.backends.cuda.matmul
    flags = ["allow_fp16_reduced_precision_reduction", "allow_bf16_reduced_precision_reduction", "allow_tf32"]
    saved = {k: getattr(mat, k) for k in flags}
    results = {}
    try:
        with torch.cuda.device(dev), torch.inference_mode():
            gen = torch.Generator(device=dev).manual_seed(42)
            for name, dtype in [
                ("fp16", torch.float16),
                ("bf16", torch.bfloat16),
                ("tf32", torch.float32),
                ("fp32", torch.float32),
            ]:
                if name == "bf16" and not torch.cuda.is_bf16_supported():
                    results[name] = {"status": "unsupported"}
                    continue
                for k in flags:
                    setattr(mat, k, k == "allow_tf32" and name == "tf32")
                n = 4096
                a = torch.randn((n, n), device=dev, dtype=dtype, generator=gen)
                b = torch.randn((n, n), device=dev, dtype=dtype, generator=gen)
                kw = {} if dtype == torch.float32 else {"out_dtype": torch.float32}
                samples = []
                for i in range(7):
                    start, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
                    start.record()
                    for _ in range(10):
                        out = torch.mm(a, b, **kw)
                    end.record()
                    end.synchronize()
                    if not torch.isfinite(out).all().item():
                        raise ValueError("Non-finite matrix result")
                    if i >= 2:
                        samples.append(20 * n**3 / start.elapsed_time(end) / 1e9)
                results[name] = dict(status="measured", samples=samples, tflops=statistics.median(samples))
                del a, b, out
            # Release cached test matrices before the next external workload.
            torch.cuda.empty_cache()
            return dict(
                torch=str(torch.__version__),
                cuda=torch.version.cuda,
                n=4096,
                seed=42,
                results=results,
            )
    finally:
        for k, value in saved.items():
            setattr(mat, k, value)


def backend_info():
    # A successful eager GEMM does not prove that Inductor used Triton.
    import importlib.metadata
    import platform

    info = dict(
        platform=sys.platform,
        machine=platform.machine(),
        interpreter=sys.executable,
        backend="torch.cuda.eager",
        tritonDistribution=None,
        tritonImport=None,
        tritonActive=False,
        gil=getattr(sys, "_is_gil_enabled", lambda: True)(),
    )
    if sys.platform == "win32":
        try:
            info["tritonDistribution"] = importlib.metadata.version("triton-windows")
            import triton

            info["tritonImport"] = triton.__version__
        except importlib.metadata.PackageNotFoundError:
            pass
        except Exception as exc:
            info["tritonError"] = type(exc).__name__
    return info


if __name__ == "__main__":
    try:
        result = test(int(sys.argv[1]), sys.argv[2], sys.argv[3] == "measure")
        jit = getattr(sys, "_jit", None)
        result["python"] = sys.version.split()[0]
        result["jitAvailable"] = bool(jit and jit.is_available())
        if sys.argv[3] != "measure":
            result.update(backend_info())
        result["jitEnabled"] = bool(jit and jit.is_enabled())
        print(json.dumps({"result": result}, allow_nan=False))
    except Exception as exc:
        print(json.dumps({"error": str(exc)[:700]}))
        sys.exit(1)
