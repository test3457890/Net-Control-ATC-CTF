"""Explicitly publish reviewed docs/wiki pages using the operator's Git login."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://github.com/test3457890/Net-Control-ATC-CTF.wiki.git'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='commit and push the managed wiki pages')
    args = parser.parse_args()
    pages = sorted((ROOT/'docs/wiki').glob('*.md'))
    print('Managed wiki pages: ' + ', '.join(p.name for p in pages))
    if not args.apply:
        print('Preview only. After reviewing, use --apply to publish to the repository Wiki.')
        return
    with TemporaryDirectory(prefix='netcontrol-wiki-') as directory:
        target = Path(directory)/'wiki'
        subprocess.run(['git','clone',URL,str(target)],check=True)
        for page in pages:
            shutil.copyfile(page,target/page.name)
        subprocess.run(['git','add','--',*[p.name for p in pages]],cwd=target,check=True)
        result = subprocess.run(['git','diff','--cached','--quiet'],cwd=target)
        if result.returncode == 0:
            print('Wiki pages already match.'); return
        if result.returncode != 1:
            raise RuntimeError('Could not inspect staged wiki changes.')
        subprocess.run(['git','commit','-m','Refresh Net Control training documentation'],cwd=target,check=True)
        subprocess.run(['git','push','origin','HEAD'],cwd=target,check=True)
        print('Wiki pages published.')


if __name__=='__main__':
    main()
