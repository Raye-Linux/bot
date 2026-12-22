#!/usr/bin/env python3
"""The Cloudflare git mirror: bare copies of the Raye repos, readable over plain HTTP
(git's dumb protocol), at https://dl.rayelinux.com/git/<repo>.git (Cloudflare R2, not
our servers; our own server is Forgejo, git.rayelinux.com). Rebuilt from
the GitHub-backed bare copies of mirror-sync.py on every run, then synced to R2.
The R2 keys are read from $RAYE_R2_ENV and stay in the environment."""
import os, pathlib, shutil, subprocess, sys, tempfile
SRC = os.environ.get("RAYE_SRC", "/srv/raye")   # checkouts of iso and website
sys.path.insert(0, f"{SRC}/iso/tools")
import importlib.machinery, importlib.util
loader = importlib.machinery.SourceFileLoader("publish_r2", f"{SRC}/iso/tools/publish-r2")
spec = importlib.util.spec_from_loader("publish_r2", loader); pr2 = importlib.util.module_from_spec(spec); loader.exec_module(pr2)
REPOS = "account apps archive bot community desktop files handbook installer iso kernel package-files raye-arch raye-desktop raye-proton raye-shade settings store theme update website wine".split()
STAGE = pathlib.Path(os.environ.get("RAYE_GIT_MIRROR_STAGE", "/var/tmp/raye/git-mirror"))
BARE = pathlib.Path(os.environ.get("RAYE_MIRROR_STAGE", "/var/tmp/raye/mirror"))
values = pr2.read_env(os.environ.get("RAYE_R2_ENV", "/etc/raye-mirror/r2.env"))
STAGE.mkdir(parents=True, exist_ok=True)
for r in REPOS:
    dest = STAGE / f"{r}.git"
    if dest.exists(): shutil.rmtree(dest)
    # Source is the GitHub-backed bare mirror that mirror-sync.py keeps: it holds
    # exactly the refs GitHub publishes (main, dev, hotfix/*, tags). Cloning
    # a working tree instead put every internal work branch (v1/*, fix/*) on the public
    # mirror, and left it behind whenever the working tree was behind GitHub.
    src = BARE / f"{r}.git"
    if not src.exists():
        raise SystemExit(f"{src} is missing: run mirror-sync.py first (it fetches from GitHub)")
    subprocess.run(["git", "-c", f"safe.directory={src}", "clone", "-q", "--bare", "--no-hardlinks",
                    str(src), str(dest)], check=True, env=os.environ | {"HOME": "/root"})
    g = ["git", "--git-dir", str(dest)]
    subprocess.run(g + ["remote", "remove", "origin"], check=False, capture_output=True)
    subprocess.run(g + ["config", "gitweb.description", f"Raye Linux {r}"], check=True)
    subprocess.run(g + ["repack", "-q", "-a", "-d"], check=True)
    subprocess.run(g + ["update-server-info"], check=True)
    (dest / "description").write_text(f"Raye Linux {r}\n")
    shutil.rmtree(dest / "hooks", ignore_errors=True)
# web pages, so a browser that opens one of these addresses gets a real page
import html, importlib.util as _u
import raye_pages as rp
_s = _u.spec_from_file_location("site_pages", f"{SRC}/website/tools/build_pages.py")
site = _u.module_from_spec(_s); _s.loader.exec_module(site)
DESC = {name: en for name, en, fr in site.REPOS}
GL = getattr(site, "GITLAB_NAME", {})
def wrap(title, body):
    return (f"{rp.DOCTYPE}\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{html.escape(title)} &middot; Raye Linux source code</title>\n<style>{rp.STYLE}"
            "pre{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;"
            "white-space:pre-wrap;word-break:break-all;color:var(--text)}</style>\n</head>\n<body>\n<main>\n"
            f"<header>{rp._eye()}<span>Raye Linux source code</span></header>\n{body}\n"
            "<footer>Raye Linux &middot; <a href=\"https://rayelinux.com/en/source/\">all repositories</a>"
            " &middot; <a href=\"https://git.rayelinux.com/Raye-Linux\">Raye server</a>"
            " &middot; <a href=\"https://rayelinux.com/\">rayelinux.com</a></footer>\n</main>\n</body>\n</html>\n")
rows = []
for r in REPOS:
    url = f"https://dl.rayelinux.com/git/{r}.git"
    desc = DESC.get(r, "")
    links = [("GitHub", f"https://github.com/Raye-Linux/{r}"), ("Codeberg", f"https://codeberg.org/Raye-Linux/{r}"),
             ("GitLab", f"https://gitlab.com/raye-linux/{GL.get(r, r)}"),
             ("Raye server", f"https://git.rayelinux.com/Raye-Linux/{r}")]
    other = " &middot; ".join(f'<a href="{u}" rel="noopener">{n}</a>' for n, u in links)
    body = (f"<h1>{html.escape(r)}</h1>\n" + (f"<p>{html.escape(desc)}</p>\n" if desc else "") +
            "<p>This is a git repository. Clone it with:</p>\n"
            f"<pre>git clone {url}</pre>\n<p>The same code, commit for commit, is also on {other}.</p>")
    (STAGE / f"{r}.git" / "index.html").write_text(wrap(r, body))
    if r in DESC:
        rows.append(f'<tr><td class="n"><a href="{r}.git/">{r}</a></td><td class="d">{html.escape(desc)}</td></tr>')
body = ("<h1>dl.rayelinux.com/git</h1>\n<p>Copies of the Raye Linux repositories on Cloudflare, readable by git over plain HTTPS. "
        "Open one for its clone command.</p>\n<table>\n<thead><tr><th>Repository</th><th class=\"d\">What</th></tr></thead>\n"
        "<tbody>\n" + "\n".join(rows) + "\n</tbody>\n</table>")
(STAGE / "index.html").write_text(wrap("Repositories", body))
with tempfile.TemporaryDirectory() as t:
    env = pr2.rclone_env(values, os.path.join(t, "rclone.conf"))
    p = subprocess.run(["rclone", "sync", str(STAGE), f"r2:{values['R2_BUCKET']}/git", "--s3-no-head",
                        "--header-upload", "Cache-Control: public, max-age=300", "--checksum", "-q"], env=env)
    sys.exit(p.returncode)
