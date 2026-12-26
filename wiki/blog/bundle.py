"""Join the articles into one page for publishing as a single web page.

    python wiki/blog/bundle.py OUT_DIR

Reads the .html files, blog.css and the scripts next to this file and writes
OUT_DIR/index.html. Links between articles become #name links. Changes nothing here.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEEP_FIELDS = """<script type="module">const h=self.claude?.hot,$=i=>document.getElementById(i),v=e=>/checkbox|radio/.test(e.type)?e.checked:e.value,was={},t={},L=new Promise(r=>addEventListener('DOMContentLoaded',r)).then(()=>document.querySelectorAll('input,textarea,select').forEach(e=>{was[e.id]=v(e)}));let n=0;for(const x of['keydown','pointerdown'])addEventListener(x,e=>e.isTrusted&&(n=0),true);addEventListener('input',e=>{t[e.target.id]=1;h?.snapshot(()=>({_:Object.keys(t).filter(i=>i in was&&$(i)).map(i=>[i,was[i],v($(i))]),n:n+1}))},true);h?.ready(async d=>{await L;if((n=d.n|0)<9)d._?.forEach(([i,a,b])=>{const e=$(i),c=e&&v(e);if(e&&was[i]===a&&c!==b)if(b===!!b)e.click();else if(e.value=b,e.value!==b)e.value=c;else for(const x of['input','change'])e.dispatchEvent(new Event(x,{bubbles:true}))})})</script>"""
ROUTER = """
const pages = [...document.querySelectorAll('[data-page]')];
const show = () => {
  const id = location.hash.slice(1), page = pages.find((p) => p.dataset.page === id) || pages[0];
  pages.forEach((p) => { p.hidden = p !== page; });
  const part = page === pages[0] && id && document.getElementById(id);
  if (part) part.scrollIntoView(); else scrollTo(0, 0);
};
addEventListener('hashchange', show); show();
"""


def parts(name):
    text = (HERE / name).read_text(encoding='utf-8')
    head, rest = text.split('</header>', 1)
    return head + '</header>', rest.split('<footer>', 1)[0], '<footer>' + rest.split('<footer>', 1)[1].split('</footer>')[0] + '</footer>'


def main():
    head, index, footer = parts('index.html')
    names = list(dict.fromkeys(re.findall(r'href="([a-z-]+)\.html"', index.split('<main', 1)[1])))
    html = f'<div data-page="index">{index}</div>'
    html += ''.join(f'<div data-page="{n}" hidden>{parts(n + ".html")[1]}</div>' for n in names)
    page = head + '\n' + html + '\n' + footer
    page = page.replace('<link rel="stylesheet" href="blog.css">', '<style>\n' + (HERE / 'blog.css').read_text(encoding='utf-8') + '</style>')
    page = page.replace('<script src="theme.js"></script>', '<script>\n' + (HERE / 'theme.js').read_text(encoding='utf-8') + '</script>')
    page = page.replace('href="index.html#', 'href="#').replace('href="index.html"', 'href="#index"')
    page = re.sub(r'href="([a-z-]+)\.html"', r'href="#\1"', page)
    code = ''.join((HERE / f).read_text(encoding='utf-8') for f in ('blog.js', 'labs-learning.js', 'labs-building.js'))
    page += f'\n<script>\n{code}\nBlog.start();\n{{{ROUTER}}}\n</script>\n{KEEP_FIELDS}\n</body>\n</html>\n'
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / 'index.html').write_text(page, encoding='utf-8')
    print(f'{len(names)} articles, {len(page) // 1024} KB')


if __name__ == '__main__':
    main()
