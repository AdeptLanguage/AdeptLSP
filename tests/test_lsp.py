"""Test the built Adept 2.8 language server over stdio."""

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


def request(method, id, **params):
    return dict(jsonrpc="2.0", id=id, method=method, params=params)


def notification(method, **params):
    return dict(jsonrpc="2.0", method=method, params=params)


def frame(message, header=b"Content-Length", ensure_ascii=False):
    data = message if isinstance(message, bytes) else json.dumps(
        message, ensure_ascii=ensure_ascii
    ).encode()
    return header + b": " + str(len(data)).encode() + b"\r\n\r\n" + data


def read_frames(data):
    stream = io.BytesIO(data)
    messages = []
    while stream.tell() < len(data):
        headers = {}
        while True:
            line = stream.readline()
            if line == b"\r\n":
                break
            name, value = line.split(b":", 1)
            headers[name.lower()] = value.strip()
        size = int(headers[b"content-length"])
        body = stream.read(size)
        if len(body) != size:
            raise ValueError("Incomplete response body")
        messages.append(json.loads(body))
    return messages


class LanguageServerTests(unittest.TestCase):
    def run_server(self, *messages, expected_status=0):
        inputs = b"".join(m if isinstance(m, bytes) else frame(m) for m in messages)
        result = subprocess.run(
            [SERVER, "--infrastructure", COMPILER_ROOT],
            input=inputs, capture_output=True, timeout=10,
        )
        self.assertEqual(
            result.returncode, expected_status,
            f"{result.stderr.decode(errors='replace')}\nstdout: {result.stdout[-1000:]!r}",
        )
        return read_frames(result.stdout)

    def session(self, *messages):
        return self.run_server(
            request("initialize", "init"), notification("initialized"),
            *messages, request("shutdown", "done"), notification("exit"),
        )[1:-1]

    def test_framing_errors_and_shutdown(self):
        messages = self.run_server(
            frame(request("initialize", "start"), header=b"content-length"),
            frame(b"{"),
            notification("example/ignored"),
            request("example/unknown", "x" * 320),
            request("shutdown", 31),
            request("example/afterShutdown", 32),
            notification("exit"),
        )
        self.assertEqual([m["id"] for m in messages], ["start", None, "x" * 320, 31, 32])
        self.assertEqual(messages[0]["result"]["capabilities"]["positionEncoding"], "utf-16")
        self.assertEqual(messages[1]["error"]["code"], -32700)
        self.assertEqual(messages[2]["error"]["code"], -32601)
        self.assertIsNone(messages[3]["result"])
        self.assertEqual(messages[4]["error"]["code"], -32600)

    def test_clean_and_truncated_eof(self):
        for data in (b"", b"Content-Length:", b"Content-Length: 10\r\n\r\n{"):
            with self.subTest(data=data):
                self.assertEqual(self.run_server(data, expected_status=1), [])
        replies = self.run_server(request("initialize", 1), request("shutdown", 2))
        self.assertIsNone(replies[-1]["result"])

    def test_unsaved_symbols_and_half_open_ranges(self):
        with tempfile.TemporaryDirectory() as directory:
            uri = (Path(directory) / "unsaved file.adept").as_uri()
            document = {"uri": uri}
            code = "alias Count = int\ndefine ANSWER = 42\nfunc helper() Count = ANSWER\nfunc main() int = helper()"
            messages = self.session(
                notification("textDocument/didOpen", textDocument=dict(document, text=code, version=1)),
                request("textDocument/hover", 1, textDocument=document, position={"line": 3, "character": 18}),
                request("textDocument/hover", 2, textDocument=document, position={"line": 3, "character": 24}),
                request("textDocument/definition", 3, textDocument=document, position={"line": 2, "character": 15}),
                request("textDocument/definition", 4, textDocument=document, position={"line": 2, "character": 23}),
                request("textDocument/definition", 5, textDocument=document, position={"line": 3, "character": 20}),
                request("textDocument/completion", 6, textDocument=document, position={"line": 3, "character": 20}),
            )
        self.assertEqual(messages[0]["params"]["diagnostics"], [])
        self.assertIn("helper()", messages[1]["result"]["contents"]["value"])
        self.assertIsNone(messages[2]["result"])
        for message, line in zip(messages[3:6], range(3)):
            self.assertEqual(message["result"][0]["uri"], uri)
            self.assertEqual(message["result"][0]["range"]["start"]["line"], line)
        completion = messages[6]["result"]
        self.assertFalse(completion["isIncomplete"])
        self.assertTrue({"helper", "Count", "ANSWER"} <= {i["label"] for i in completion["items"]})

    def test_utf16_diagnostics_lifecycle_and_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            uri = (Path(directory) / "unicode.adept").as_uri()
            document = {"uri": uri}
            valid = "func good() int = 1\r\nfunc main() int {\r\n    value String = \"😀\"; return good()\r\n}"
            invalid = valid.replace("good()\r\n}", "@\r\n}")
            location = {"line": 2, "character": 33}
            over_symbol = request("textDocument/hover", 1, textDocument=document, position=location)

            def change(text, version):
                return notification("textDocument/didChange", textDocument=dict(document, version=version),
                                    contentChanges=[{"text": text}])

            messages = self.session(
                frame(notification("textDocument/didOpen", textDocument=dict(document, text=valid, version=1)),
                      ensure_ascii=True),
                over_symbol,
                change(invalid, 3),
                request("textDocument/completion", 2, textDocument=document, position=location),
                change(valid, 2),
                change(valid, 4),
                notification("textDocument/didClose", textDocument=document),
                request("textDocument/hover", 3, textDocument=document, position=location),
            )
        self.assertEqual(messages[0]["params"]["diagnostics"], [])
        self.assertIn("good()", messages[1]["result"]["contents"]["value"])
        diagnostic, = messages[2]["params"]["diagnostics"]
        self.assertIn("Unrecognized symbol", diagnostic["message"])
        self.assertEqual(diagnostic["range"], {
            "start": {"line": 2, "character": 32}, "end": {"line": 2, "character": 33},
        })
        self.assertEqual(messages[3]["result"]["items"], [])
        self.assertEqual(messages[4]["params"]["version"], 4)
        self.assertEqual(messages[4]["params"]["diagnostics"], [])
        self.assertEqual(messages[5]["params"]["diagnostics"], [])
        self.assertIsNone(messages[6]["result"])

    def test_relative_import_and_escaped_definition_uri(self):
        with tempfile.TemporaryDirectory(prefix="adept lsp ") as directory:
            base = Path(directory).resolve()
            dependency = base / "some #source.adept"
            dependency.write_bytes(b"\r\nfunc imported() int = 2\r\n")
            uri = (base / "main.adept").as_uri()
            document = {"uri": uri}
            code = 'import "some #source.adept"\nfunc main() int = imported()'
            messages = self.session(
                notification("textDocument/didOpen", textDocument=dict(document, text=code, version=1)),
                request("textDocument/definition", 1, textDocument=document, position={"line": 1, "character": 20}),
            )
        self.assertEqual(messages[0]["params"]["diagnostics"], [])
        location, = messages[1]["result"]
        self.assertEqual(location["uri"], dependency.as_uri())
        self.assertEqual(location["range"]["start"], {"line": 1, "character": 0})

    def test_completion_while_typing_a_function_call(self):
        with tempfile.TemporaryDirectory() as directory:
            document = {"uri": (Path(directory) / "main.adept").as_uri()}
            code = 'import terminal\nfunc previous() {}\nfunc main() {\n    %s\n}'
            messages = self.run_server(
                request("initialize", 0),
                notification("textDocument/didOpen", textDocument=dict(document, text=code % "", version=1)),
                notification("textDocument/didChange", textDocument=dict(document, version=2),
                             contentChanges=[{"text": code % "pri"}]),
                request("textDocument/completion", 1, textDocument=document, position={"line": 3, "character": 7}),
                notification("textDocument/didChange", textDocument=dict(document, version=3),
                             contentChanges=[{"text": code % "print("}]),
                request("textDocument/completion", 2, textDocument=document, position={"line": 3, "character": 10},
                        context={"triggerKind": 2, "triggerCharacter": "("}),
                request("shutdown", 3),
                notification("exit"),
            )
        self.assertIn("(", messages[0]["result"]["capabilities"]["completionProvider"]["triggerCharacters"])
        for diagnostics, response in ((messages[2], messages[3]), (messages[4], messages[5])):
            self.assertTrue(diagnostics["params"]["diagnostics"])
            completion = response["result"]
            self.assertTrue(completion["isIncomplete"])
            self.assertTrue({"print", "previous"} <= {item["label"] for item in completion["items"]})

    def test_completion_replaces_full_qualified_identifier(self):
        with tempfile.TemporaryDirectory() as directory:
            document = {"uri": (Path(directory) / "main.adept").as_uri()}
            declarations = (
                "func Range\\empty() {}\n"
                "func Range\\full() {}\n"
                "func Other\\empty() {}\n"
                "func empty() {}\n"
            )
            code = declarations + 'func main() {\n    note String = "😀"; %s\n}'
            start = len('    note String = "😀"; '.encode("utf-16-le")) // 2
            cases = [
                ("Range\\", len("Range\\"), {"Range\\empty", "Range\\full"}),
                ("Range\\em", len("Range\\em"), {"Range\\empty"}),
                ("Range\\empty()", len("Range\\em"), {"Range\\empty"}),
            ]
            messages = []
            for version, (expression, cursor, _) in enumerate(cases, 1):
                if version == 1:
                    messages.append(notification("textDocument/didOpen",
                                                 textDocument=dict(document, text=code % expression, version=version)))
                else:
                    messages.append(notification("textDocument/didChange", textDocument=dict(document, version=version),
                                                 contentChanges=[{"text": code % expression}]))
                messages.append(request("textDocument/completion", version, textDocument=document,
                                        position={"line": 5, "character": start + cursor}))
            replies = self.session(*messages)
        for (expression, cursor, labels), response in zip(cases, replies[1::2]):
            with self.subTest(expression=expression, cursor=cursor):
                items = response["result"]["items"]
                self.assertEqual({item["label"] for item in items}, labels)
                for item in items:
                    self.assertEqual(item["textEdit"], {
                        "range": {
                            "start": {"line": 5, "character": start},
                            "end": {"line": 5, "character": start + len(expression.removesuffix("()"))},
                        },
                        "newText": item["label"],
                    })

    def test_completion_lists_only_visible_local_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            document = {"uri": (Path(directory) / "locals.adept").as_uri()}
            lines = [
                "func earlier(other int) {}",
                "func calculate(parameter int, arguments ...) int {",
                "    outer int = parameter",
                "    if true {",
                "        inner int = outer",
                "        outer int = inner",
                "        ",
                "    }",
                "    ",
                "    later int = 2",
                "    return outer",
                "}",
                "func expression(input int) int = input",
            ]
            valid = "\n".join(lines)
            lines[6] = "        print("
            incomplete = "\n".join(lines)

            def complete(id, line, character):
                return request("textDocument/completion", id, textDocument=document,
                               position={"line": line, "character": character})

            messages = self.session(
                notification("textDocument/didOpen", textDocument=dict(document, text=valid, version=1)),
                complete(1, 2, 4),
                complete(2, 6, 8),
                complete(3, 8, 4),
                complete(4, 12, len(lines[12])),
                complete(5, 11, 1),
                notification("textDocument/didChange", textDocument=dict(document, version=2),
                             contentChanges=[{"text": incomplete}]),
                complete(6, 6, 14),
            )
        self.assertEqual(messages[0]["params"]["diagnostics"], [])
        self.assertTrue(messages[6]["params"]["diagnostics"])
        expected = [
            {"parameter", "arguments"}, {"parameter", "arguments", "outer", "inner"},
            {"parameter", "arguments", "outer"}, {"input"}, set(),
            {"parameter", "arguments", "outer", "inner"},
        ]
        results = messages[1:6] + messages[7:]
        self.assertEqual(len(results), len(expected))
        for message, labels in zip(results, expected):
            with self.subTest(id=message["id"]):
                locals = [item["label"] for item in message["result"]["items"] if item["kind"] == 6]
                self.assertCountEqual(locals, labels)

    def test_completion_in_loops_and_switch_cases(self):
        lines = [
            "func main() {",
            "    values 2 int",
            "    for(i int = 0; i < 2; i++) {",
            "        each value int in values {",
            "            repeat 2 using step {",
            "                // inner loop",
            "            }",
            "        }",
            "        // outer loop",
            "    }",
            "    switch 1 {",
            "    case 1",
            "        inCase int",
            "        // first case",
            "    default",
            "        // default case",
            "    }",
            "}",
        ]
        checks = {
            "inner loop": {"values", "i", "value", "idx", "step"},
            "outer loop": {"values", "i"},
            "first case": {"values", "inCase"},
            "default case": {"values"},
        }
        with tempfile.TemporaryDirectory() as directory:
            document = {"uri": (Path(directory) / "scopes.adept").as_uri()}
            requests = [
                request("textDocument/completion", index, textDocument=document,
                        position={"line": index, "character": line.index("//")})
                for index, line in enumerate(lines) if "//" in line
            ]
            diagnostics, *completions = self.session(
                notification("textDocument/didOpen",
                             textDocument=dict(document, text="\n".join(lines), version=1)),
                *requests,
            )

        self.assertEqual(diagnostics["params"]["diagnostics"], [])
        self.assertEqual(len(completions), len(checks))
        for reply in completions:
            marker = lines[reply["id"]].split("// ", 1)[1]
            with self.subTest(scope=marker):
                locals = [item["label"] for item in reply["result"]["items"] if item["kind"] == 6]
                self.assertCountEqual(locals, checks[marker])

    def test_standard_library_and_parse_error_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            document = {"uri": (Path(directory) / "main.adept").as_uri()}
            valid = "import basics\nfunc helper() int = 1"
            messages = self.session(
                notification("textDocument/didOpen", textDocument=dict(document, text=valid, version=1)),
                notification("textDocument/didChange", textDocument=dict(document, version=2),
                             contentChanges=[{"text": "import basics\nfunc helper(}"}]),
                request("textDocument/completion", 2, textDocument=document, position={"line": 1, "character": 11}),
                notification("textDocument/didChange", textDocument=dict(document, version=3),
                             contentChanges=[{"text": valid}]),
                request("textDocument/completion", 3, textDocument=document, position={"line": 1, "character": 11}),
            )
        self.assertEqual(messages[0]["params"]["diagnostics"], [])
        diagnostic, = messages[1]["params"]["diagnostics"]
        self.assertEqual(diagnostic["severity"], 1)
        self.assertEqual(diagnostic["range"]["start"]["line"], 1)
        incomplete = messages[2]["result"]
        self.assertTrue(incomplete["isIncomplete"])
        self.assertNotIn("helper", {item["label"] for item in incomplete["items"]})
        self.assertEqual(messages[3]["params"]["diagnostics"], [])
        self.assertIn("helper", {item["label"] for item in messages[4]["result"]["items"]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--adept", default="adept")
    parser.add_argument("--server", default="adeptls")
    args, unittest_args = parser.parse_known_args()
    server = Path(args.server).resolve()
    if not server.exists() and server.with_suffix(".exe").exists():
        server = server.with_suffix(".exe")
    SERVER = str(server)
    # Adept 2.8 can exit with status 1 after successfully printing --root.
    compiler = subprocess.run([args.adept, "--root"], capture_output=True, text=True)
    COMPILER_ROOT = compiler.stdout.strip()
    if not COMPILER_ROOT or not (Path(COMPILER_ROOT) / "import" / "2.8").is_dir():
        parser.error(f"Cannot locate the Adept 2.8 standard library: {compiler.stderr.strip()}")
    # Also exercise normalization of compiler roots supplied without a trailing separator.
    COMPILER_ROOT = COMPILER_ROOT.rstrip("/" + os.sep)
    unittest.main(argv=[__file__, *unittest_args])
