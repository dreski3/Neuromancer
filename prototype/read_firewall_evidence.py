"""Read named nftables packet and byte counters as JSON."""

import argparse
import json
import subprocess


def read_counters(table, family="inet", command=("nft",)):
    output = subprocess.check_output(
        [*command, "-j", "list", "counters", family, table],
        text=True,
        timeout=5,
    )
    return {
        counter["name"]: {"packets": counter["packets"], "bytes": counter["bytes"]}
        for item in json.loads(output)["nftables"]
        if (counter := item.get("counter")) is not None
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table")
    parser.add_argument("--family", choices=("inet", "ip", "ip6"), default="inet")
    args = parser.parse_args()
    try:
        print(json.dumps(read_counters(args.table, args.family)))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
