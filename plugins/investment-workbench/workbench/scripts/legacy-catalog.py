import ast, json, pathlib, sys
root=pathlib.Path(sys.argv[1])
items=[]
for name in ['server.py','analysis_guide.py','fund_model.py','fund_ledger.py','strategy_store.py']:
    p=root/name
    if not p.exists(): continue
    tree=ast.parse(p.read_text(encoding='utf-8-sig'))
    for n in ast.walk(tree):
        if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
        if not any(isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and d.func.attr=='tool' for d in n.decorator_list):continue
        items.append({'name':n.name,'description':ast.get_docstring(n) or '', 'source':name,'parameters':[a.arg for a in n.args.args]})
print(json.dumps(items,ensure_ascii=False))
