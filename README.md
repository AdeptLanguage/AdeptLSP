# AdeptLSP
Adept Language Server

## Installation

[Download `adeptls` binary for your platform](https://github.com/AdeptLanguage/AdeptLSP/releases/tag/nightly) or build it from source, then follow the directions below for your editor:

#### Neovim

You can add something like the following to your `init.lua`.

Make sure to replace the path given for `--infrastructure` with the output of running `adept --root`.

Also make sure to replace the path to `adeptls` inside the `cmd` table with the path to it on your system.

```
vim.api.nvim_create_autocmd("FileType", {
    pattern = "adept",
    callback = function()
        local client = vim.lsp.start({
            name = "adeptls",
            cmd = {
                "/Users/isaac/AdeptProjects/AdeptLSP/adeptls",
                "--infrastructure",
                "/Users/isaac/Projects/Adept/build/macOS-Release/"
            },
        })
        vim.lsp.buf_attach_client(0, client)
    end
})
```

#### Sublime Text

- Step 1: Install [LSP Package](https://github.com/sublimelsp/LSP) from Package Control 
- Step 2: Open LSP Settings by clicking menu `Sublime Text -> Settings -> Package Settings -> LSP -> Settings`
- Step 3: Add client for `adeptls` to configuration. See below for example `LSP.sublime-settings`:


```
{
    "clients": {
        "adeptls": {
            "enabled": true,
            "command": [
                "/Users/isaac/AdeptProjects/AdeptLSP/adeptls",
                "--infrastructure",
                "/Users/isaac/Projects/Adept/build/macOS-Release/"
            ],
            "selector": "source.adept"
        }
    }
}
```

- Step 4: Make sure to replace the path given for `--infrastructure` with the output of running `adept --root`.
- Step 5: Also make sure to replace the path to `adeptls` inside the `command` array with the path to it on your system.

## Compiling from Scratch

You can compile `adeptls` by navigating to the project folder, and then running:

```
make
```

(and then the result is `./adeptls`)

##### Why Makefile?

Since this LSP relies on C code for the actual code insight, a `Makefile` is provided.

The `Makefile` builds both the frontend language server which handles processing/communication and the backend insight server which performs the code analysis.

To only rebuild the frontend, you can build it like a normal Adept project using:

```
adept
```


## Running the tests

Run `make test` with Adept 2.8 and Python 3 on your PATH. The tests launch the
built server and send LSP messages over stdio. They cover document changes,
UTF-16 positions, diagnostics, and navigation within open buffers and imports.

The server uses Adept's lexer and parser for insight. Hover and go-to-definition
match names in the parsed declarations and can return multiple matches for
overloads. Diagnostics cover lexing and parsing.

## Refreshing Insight

After updating the upstream Adept 2.8 checkout, point the refresh target at the
source checkout and an existing CMake build directory for it.

```sh
make refresh-insight ADEPT_SOURCE=/path/to/Adept ADEPT_BUILD=/path/to/Adept/build/macOS-Release
make test
```

The target runs Adept's upstream `insight` target and copies the generated
sources and headers into `src/backend/INSIGHT`.
