"""Check the documentation data Mooncakes displays. Network is opt-in."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import urllib.request

MODULE = '3518936226-afk/moonprobe'
LANDINGS = {
    '': ('MoonProbe', 'moon add ', 'assert_chunks', 'reducedCuts'),
    'stream': ('assert_chunks', 'partition_test.mbt', 'run_chunks', 'ORACLE'),
    'engine': ('compile_schema', 'validate_ir', 'MIN_LENGTH'),
    'examples/library': ('moon run examples/library', 'passed'),
    'examples/stream': ('moon run examples/stream', 'verify_witness'),
    'examples/reference': ('moon run examples/reference', 'Reference FAIL'),
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def check_text(body, folder, version):
    required = list(LANDINGS[folder])
    if folder in ('', 'stream', 'engine'):
        required.append('moon add '+MODULE+'@'+version)
    missing = [item for item in required if item not in body]
    page = folder or 'module'
    require('does not have a README file' not in body and not missing,
            page+' README missing or incomplete: '+str(missing))
    return len(required)


def check_generated(package, out, version):
    log = subprocess.run(['moon','doc','--frozen','--target-dir',str(out)],
                         cwd=package, capture_output=True,timeout=180)
    require(log.returncode==0,log.stderr.decode('utf8','replace')[-1200:])
    pages = {}
    for folder in LANDINGS:
        resource = out/'doc'/MODULE/folder/'resource.json'
        info = json.loads(resource.read_bytes())
        body = info['readme_content'].replace('\r\n','\n')
        checks = check_text(body,folder,version)
        original = (package/folder/'README.md').read_text(encoding='utf8')
        require(body.strip() == original.strip(), 'doc drift at '+str(folder or 'module'))
        pages[folder or 'module'] = dict(checks=checks,
            contentSHA256=hashlib.sha256(original.encode()).hexdigest())
    return pages


class Visible(HTMLParser):
    """Only inspect visible markup, ignoring text in hydration data and styles."""
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.root = 0
        self.content = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','svg','template'):
            self.depth += 1
        if tag == 'div':
            if self.root:
                self.root += 1
            elif dict(attrs).get('id') == 'readme':
                self.root = 1

    def handle_endtag(self, tag):
        if tag in ('script','style','svg','template'):
            self.depth -= 1
        if self.root and tag == 'div':
            self.root -= 1

    def handle_data(self, data):
        if not self.depth and self.root:
            self.content.append(data)


def check_live(version):
    require(re.fullmatch(r'\d+\.\d+\.\d+',version), 'expected a numeric version')
    rows = {}
    for folder in LANDINGS:
        url = 'https://mooncakes.io/docs/'+MODULE+'@'+version
        if folder:
            url += '/'+folder
        with urllib.request.urlopen(url,timeout=40) as response:
            require(response.status == 200, 'unexpected HTTP status')
            html = response.read(4_000_000).decode('utf8')
        parser = Visible()
        parser.feed(html)
        text = ' '.join(''.join(parser.content).split())
        count = check_text(text,folder,version)
        rows[folder or 'module'] = dict(url=url,checks=count,characters=len(text))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',required=True,help='Published version. Reads six public documentation pages.')
    args=parser.parse_args()
    print(json.dumps(dict(status='PASS',pages=check_live(args.live)),indent=2))


if __name__=='__main__':
    main()
