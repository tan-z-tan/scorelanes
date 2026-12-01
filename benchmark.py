"""Count both sides of each verified example with the same text tokenizer."""
from pathlib import Path
from xml.etree import ElementTree as ET

import tiktoken

from scorelanes import read_lanes, read_xml

EXAMPLES = Path(__file__).parent / "examples"


def main():
    print("example tokenizer scorelanes musicxml abc")
    for path in sorted(EXAMPLES.glob("*.scorelanes")):
        lanes = path.read_text(encoding="utf-8").strip()
        root = ET.parse(path.with_suffix(".musicxml")).getroot()
        # Remove indentation only. Preserve part names and other text values.
        for node in root.iter():
            if len(node) and node.text and node.text.isspace():
                node.text = None
            node.tail = None
        xml = ET.tostring(root, encoding="unicode", short_empty_elements=True).replace(" />", "/>")
        if read_lanes(lanes) != read_xml(xml):
            raise ValueError(f"{path.name}: paired scores differ")
        # Hand-written ABC 2.1 for comparison; ABC cannot carry per-note stems or explicit beam levels.
        abc_path = path.with_suffix(".abc")
        abc = abc_path.read_text(encoding="utf-8").strip() if abc_path.exists() else None
        for name in ("cl100k_base", "o200k_base"):
            encode = tiktoken.get_encoding(name).encode_ordinary
            print(path.stem, name, len(encode(lanes)), len(encode(xml)), len(encode(abc)) if abc else "-")


if __name__ == "__main__":
    main()
