# LLM Autotune Bot on Debian

Install the downloaded package from its containing directory. APT resolves the listed runtime dependencies.

```sh
sudo apt install ./llm-autotune-bot_1.1.12-5_all.deb
llm-autotune-bot commands
```

For an MCP client, configure `/usr/bin/llm-autotune-bot` as the command and `mcp` as the only argument. This launches the server over standard input and output. No daemon runs at boot.

`llm-autotune-bot schema benchmark.run` lists the settings for a benchmark. `llm-autotune-bot call models.local` lists local GGUF models. Supply model files and your own compatible llama.cpp executable to run inference. GPU availability and Windows integrations depend on the host.

## Build from this checkout

Use a clean Git checkout on Linux with Python 3.11 or newer, Git and dpkg-dev. Run as an ordinary user. Use an empty destination and install the listed package dependencies before running the isolated CLI and MCP check.

```sh
python3 -IB packaging-deb/build.py dist
python3 -IB packaging-deb/check.py dist/llm-autotune-bot_1.1.12-5_all.deb
```

Use `sudo apt remove llm-autotune-bot` to remove the package. Your account's settings and data remain on disk.
