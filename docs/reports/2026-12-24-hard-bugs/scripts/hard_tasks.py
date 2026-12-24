"""Build standalone subjects for harder BugsInPy bugs: the upstream function plus every top-level name it uses."""
import ast, json, re, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
SHA = "11c5f1eea954a42132cfd06bf257766a7963e0fd"
YT = [1, 3, 5, 6, 7, 10, 11, 13, 15, 17, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 34, 41, 43]
TODO = [("youtube-dl", n, "youtube_dl/utils.py") for n in YT] + [("tornado", 9, "tornado/httputil.py"), ("scrapy", 15, "scrapy/utils/url.py")]
SHIM = '''import base64, binascii, calendar, codecs, collections, datetime, email.utils, functools, html.entities, itertools, json, math, operator, os, re, sys, time, urllib.parse, urllib.request, xml.etree.ElementTree
from html.parser import HTMLParser as compat_HTMLParser
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin as _uj, urlparse, urlunparse
compat_str = str; compat_chr = chr; compat_basestring = str; compat_urlparse = urllib.parse; compat_urllib_parse = urllib.parse
compat_urllib_parse_urlparse = urlparse; compat_html_entities = html.entities; compat_etree_fromstring = xml.etree.ElementTree.fromstring
compat_html_entities_html5 = html.entities.html5; compat_parse_qs = parse_qs; compat_urllib_parse_urlencode = urlencode
compat_urllib_parse_unquote_plus = urllib.parse.unquote_plus; compat_xpath = lambda xpath: xpath; compat_struct_pack = __import__("struct").pack
'''

def git(repo, *a):
    return subprocess.check_output(["git", "-C", str(HERE / "repos" / repo), *a], text=True, stderr=subprocess.DEVNULL)

def tops(src):
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)): out[n.name] = n
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                for x in ast.walk(t):
                    if isinstance(x, ast.Name): out[x.id] = n
    return out

def closure(src, roots):
    names, seen, todo = tops(src), [], list(roots)
    while todo:
        name = todo.pop()
        if name not in names or names[name] in seen: continue
        seen.append(names[name])
        todo += [x.id for x in ast.walk(names[name]) if isinstance(x, ast.Name)]
    def text(n):
        start = min([n.lineno] + [d.lineno for d in getattr(n, "decorator_list", [])])
        return "\n".join(src.splitlines()[start - 1:n.end_lineno])
    return SHIM + "\n" + "\n\n".join(text(n) for n in sorted(seen, key=lambda n: n.lineno)) + "\n"

def build(project, n, path):
    info = git("BugsInPy", "show", f"{SHA}:projects/{project}/bugs/{n}/bug.info")
    rev = {k: re.search(k + r'_commit_id\s*=\s*"(\w+)"', info)[1] for k in ("fixed", "buggy")}
    fixed, buggy = (git(project + ".git", "show", f"{rev[k]}:{path}") for k in ("fixed", "buggy"))
    f, b = tops(fixed), tops(buggy)
    changed = [k for k in f if k not in b or ast.dump(f[k]) != ast.dump(b[k])]
    return fixed, buggy, changed

# (project, bug, file, entry point, function mutated)
PICK = [("youtube-dl", n, "youtube_dl/utils.py", e, t) for n, e, t in [
    (1, "_match_one", "_match_one"), (3, "unescapeHTML", "unescapeHTML"), (5, "unified_timestamp", "unified_timestamp"),
    (6, "parse_dfxp_time_expr", "parse_dfxp_time_expr"), (7, "js_to_json", "js_to_json"), (10, "js_to_json", "js_to_json"),
    (11, "str_to_int", "str_to_int"), (13, "urljoin", "urljoin"), (15, "js_to_json", "js_to_json"),
    (17, "cli_bool_option", "cli_bool_option"), (20, "get_elements_by_attribute", "get_elements_by_attribute"),
    (22, "_match_one", "_match_one"), (23, "js_to_json", "js_to_json"), (24, "_match_one", "_match_one"),
    (26, "js_to_json", "js_to_json"), (27, "parse_dfxp_time_expr", "parse_dfxp_time_expr"),
    (28, "unescapeHTML", "_htmlentity_transform"), (29, "unified_strdate", "unified_strdate"), (34, "js_to_json", "js_to_json"),
    (41, "unified_strdate", "unified_strdate"), (43, "url_basename", "url_basename")]]
PICK.append(("tornado", 9, "tornado/httputil.py", "url_concat", "url_concat"))

def load_tasks():
    out = []
    for project, n, path, entry, target in PICK:
        fixed, buggy, _ = build(project, n, path)
        args = ast.unparse(tops(fixed)[entry].args)
        f, b = closure(fixed, [entry]), closure(buggy, [entry])
        assert f != b, (project, n)
        out.append(dict(id=f"{project}#{n}:{entry}", entry_fn=entry, target_ast=target, fixed_src=f, buggy_src=b,
                        hint=f"Test `{entry}({args})` in `subject.py`, taken from `{project}`."))
    return out

if __name__ == "__main__":
    for project, n, path in TODO:
        fixed, buggy, changed = build(project, n, path)
        print(f"{project}#{n}", changed, "|", git("BugsInPy", "show", f"{SHA}:projects/{project}/bugs/{n}/run_test.sh").strip().split(" ")[-1])
        if "-v" in sys.argv: print(git("BugsInPy", "show", f"{SHA}:projects/{project}/bugs/{n}/bug_patch.txt"))
