"""Print CLI receipts and help without changing the caller's output encoding."""
import argparse
import codecs
import json
import sys


def print_json(value, *, stream=None, indent=2):
    stream = sys.stdout if stream is None else stream
    encoding = codecs.lookup(stream.encoding or "utf-8").name
    output = json.dumps(value, ensure_ascii=encoding != "utf-8", indent=indent)
    if getattr(stream, "buffer", None) is not None and not stream.isatty():
        # UTF-16 streams encode even ASCII braces with extra bytes. Pipes carry UTF-8 JSON.
        stream.flush()
        stream.buffer.write((output + "\n").encode("utf-8"))
    else:
        print(output, file=stream)


def print_text(value, stream, end="\n"):
    encoding = stream.encoding or "utf-8"
    print(value.encode(encoding, errors="backslashreplace").decode(encoding), end=end, file=stream)


class ConsoleParser(argparse.ArgumentParser):
    def _print_message(self, message, file=None):
        if message:
            print_text(message, sys.stderr if file is None else file, end="")
