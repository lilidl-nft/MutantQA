"""Every candidate must be catchable: one input from the upstream tests or the diff separates fixed from buggy."""
import hard_tasks, warnings
warnings.simplefilter("ignore")
W={1:("is_live",{"is_live":False}),3:("&a&quot;",),5:("Sat, 02 Jan 2016 2:03:04 PM +0000 x",),6:("",),7:('"it\\\'s"',),10:('"\\u0041b"',),11:(123,),13:(None,'rtmp://x/y'),15:("[1e5]",),17:({},"--x","y"),
20:("class","foo",'<span itemprop class="foo">x</span>'),22:('y="a b"',{"y":"a b"}),23:("{a: 1 // c\n}",),24:("y=12",{"y":"12"}),26:("[1001]",),27:("00:00:01:5",),28:("&#x110000000;",),29:("nope",),34:("{a:{b:1}}",),41:("1968-12-10",),43:("http://a/b/c/d",),9:("http://a/b",None)}
def out(src,fn,args):
    ns={}; exec(src,ns)
    try: return repr(ns[fn](*args))
    except Exception as x: return type(x).__name__
for t in hard_tasks.load_tasks():
    n=int(t["id"].split("#")[1].split(":")[0]); a=W[n]
    f,b=(out(t[k],t["entry_fn"],a) for k in("fixed_src","buggy_src"))
    print("ok " if f!=b else "SAME",t["id"],len(t["fixed_src"]),f[:60],"|",b[:60])

