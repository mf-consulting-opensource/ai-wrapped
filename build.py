"""Turn wrapped-data.json into one self-contained page.

    python3 build.py                      # wrapped-data.json -> my-wrapped/index.html
    python3 build.py --data sample/sample-data.json --out example/index.html

Reads only the JSON file. No network, no dependencies."""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWED = set("""year frozenAt tz models helperDay helpers hiresByHour peak medianSeconds longestSeconds tenure names nameCount
codexHelpers bigGo buttons perCube cd svc naps napHours wipes wipesOne retries notFound longestShiftH apologies replies canYou
alright awesome thanks still actually again ill clean fixCommits final rereads tokens cacheRead outTokens outDays commits days
streak busiest coShare linesAdded codeLines skills artifacts leaver joiner makeYourOwn""".split())


def read(p):
    with open(os.path.join(HERE, p), encoding="utf-8") as fh:
        return fh.read()


def build(data, make_your_own=None):
    unknown = sorted(set(data) - ALLOWED)
    if unknown:
        sys.exit("Unknown fields in the data file (remove them): " + ", ".join(unknown))
    data = dict(data)
    if make_your_own and "makeYourOwn" not in data:
        data["makeYourOwn"] = make_your_own
    page = read("template.html")
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    for key, val in (("/*THREE*/", read("vendor/three.min.js")), ("/*SCENES*/", read("vendor/scenes.js")), ("/*DATA*/", js)):
        assert page.count(key) == 1, key
        assert "</script" not in val.lower()
        page = page.replace(key, val)
    return page


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="wrapped-data.json")
    ap.add_argument("--out", default="my-wrapped/index.html")
    ap.add_argument("--link", default="https://github.com/mf-consulting-opensource/ai-wrapped", help="'Make your own' link on the last screen; '' to hide")
    a = ap.parse_args()
    with open(a.data, encoding="utf-8") as fh:
        data = json.load(fh)
    page = build(data, a.link or None)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"Wrote {a.out} ({len(page) // 1024} KB). Open it in a browser and check every number before you share it.")


if __name__ == "__main__":
    main()
