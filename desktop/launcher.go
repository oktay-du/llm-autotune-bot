package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	_ "embed"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"unsafe"
)

//go:embed bundle.zip
var bundle []byte
var digest string

func unpack(dir string) error {
	if fmt.Sprintf("%x", sha256.Sum256(bundle)) != digest {
		return fmt.Errorf("SHA-256 mismatch. Stopping.")
	}
	z, err := zip.NewReader(bytes.NewReader(bundle), int64(len(bundle)))
	if err != nil {
		return err
	}
	for _, f := range z.File {
		if !filepath.IsLocal(f.Name) || !f.Mode().IsRegular() {
			return fmt.Errorf("Invalid package path")
		}
		p := filepath.Join(dir, f.Name)
		if err = os.MkdirAll(filepath.Dir(p), 0700); err != nil {
			return err
		}
		rd, err := f.Open()
		if err != nil {
			return err
		}
		out, err := os.OpenFile(p, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			rd.Close()
			return err
		}
		_, err = io.Copy(out, rd)
		cerr := out.Close()
		rd.Close()
		if err != nil {
			return err
		}
		if cerr != nil {
			return cerr
		}
	}
	return nil
}
func run() error {
	base, err := os.UserCacheDir()
	if err != nil || !filepath.IsAbs(base) || filepath.VolumeName(base) == "" || strings.HasPrefix(base, "\\\\") {
		return fmt.Errorf("LOCALAPPDATA is missing or is not a local path")
	}
	dir, err := os.MkdirTemp(base, "AV-Studio-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(dir)
	if err = unpack(dir); err != nil {
		return err
	}
	state := filepath.Join(base, "App-Verbund", "LLM")
	if err = os.MkdirAll(state, 0700); err != nil {
		return err
	}
	args := []string{"-P", "-B", "-X", "utf8", "-m", "llm_autotune_bot", "studio"}
	cli := len(os.Args) > 1 && os.Args[1] == "--cli"
	if cli {
		args = append(args[:6], os.Args[2:]...)
		if len(os.Args) == 2 {
			args = append(args, "commands")
		}
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	os.Setenv("APP_CONTROL_DESKTOP_EXE", exe)
	c := exec.Command(filepath.Join(dir, "python.exe"), args...)
	c.Dir = state
	if cli {
		c.Stdin = os.Stdin
		c.Stdout = os.Stdout
		c.Stderr = os.Stderr
	}
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if os.Getenv("LLM_LAB_HOME") == "" {
		old := filepath.Join(base, "Programs", "llm-autotune-bot", "llm-lab")
		if st, e := os.Stat(old); e == nil && st.IsDir() {
			os.Setenv("LLM_LAB_HOME", old)
		}
	}
	// The pinned python314._pth limits module search. -I would ignore PYTHON_JIT.
	for _, item := range os.Environ() {
		if !strings.HasPrefix(strings.ToUpper(item), "PYTHON") {
			c.Env = append(c.Env, item)
		}
	}
	jit := "1"
	if os.Getenv("PYTHON_JIT") == "0" {
		jit = "0"
	}
	c.Env = append(c.Env, "PYTHON_JIT="+jit)
	return c.Run()
}
func main() {
	if err := run(); err != nil {
		if len(os.Args) > 1 && os.Args[1] == "--cli" {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		msg, _ := syscall.UTF16PtrFromString("Startup failed: " + err.Error())
		label, _ := syscall.UTF16PtrFromString("LLM Autotune Bot")
		syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(msg)), uintptr(unsafe.Pointer(label)), 16)
		os.Exit(1)
	}
}
