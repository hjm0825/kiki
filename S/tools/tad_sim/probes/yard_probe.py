"""Reload eleven independent files on both native map service and P1."""
import math
from site_map import SiteMap
from straight import hadmap,read_map
from yard import generate,series,JUNCTIONS


def route(audit,keys):
    mapping=audit['mapping']
    for a,b in zip(keys,keys[1:]):
        assert b in mapping[a]['successor'] and a in mapping[b]['predecessor'],(a,b)
    return round(sum(mapping[k]['length'] for k in keys),4)


def probe(control,app):
    out=control.root.parent
    models={width:SiteMap.publish(control.state,generate(channel=width)) for width in series(1.6,2.6,.1)}
    paths={site.name:site.bundle.xodr_path for site in models.values()}
    assert len(paths)==11
    raw=hadmap(app,out,next(iter(paths.values())),variants=paths)
    rows=[]
    for width,site in models.items():
        site=SiteMap.load(control.state,site.bundle.identity)
        gp=read_map(site.bundle.effective_path,out/('gp_'+str(width)+'.json'),31)
        assert len(gp['edges'])==len(site.source.references)
        actual={e['id']:e for e in gp['edges']}
        for k,ref in site.source.references.items():
            edge=actual[k]
            assert edge['start']==ref['start'] and edge['end']==ref['end']
            assert edge['speed']==ref['maxspeed'] and edge['direction']==ref['direction']
            assert edge['width']==site.source.edges[k]['properties']['lanewidth']
        lanes=raw[site.name+'/getalllanedata']['array']
        boundary={p['id']:p['array'] for p in raw[site.name+'/getalllaneboundarydata']['array']}
        links=raw[site.name+'/getalllanelinkdata']['array']
        mapping=site.audit['mapping']
        lane,=[p for p in lanes if p['rid']==mapping['channel']['road']]
        left,right=boundary[lane['lbid']],boundary[lane['rbid']]
        measured=[math.hypot(a['x']-b['x'],a['y']-b['y']) for a,b in zip(left,right)]
        assert measured and max(abs(v-width) for v in measured)<.005
        cross={}
        for name in JUNCTIONS:
            through=mapping[name+'_through']
            parent=mapping[through['predecessor'][0]]
            child=mapping[through['successor'][0]]
            matches=[item for item in links if (item['frid'],item['trid'])==(parent['road'],child['road'])]
            assert len(matches)==1,(name,len(matches))
            cross[name]=matches[0]['id']
        routes=site.source.document['s_yard']['routes']
        lengths={k:route(site.audit,v) for k,v in routes.items()}
        route(site.audit,routes['outer']+[routes['outer'][0]])
        for name in ('narrow','loading','opposite'):
            path=routes[name]
            route(site.audit,[mapping[path[0]]['predecessor'][0],*path,mapping[path[-1]]['successor'][0]])
        rows.append(dict(request=width,gp=actual['channel']['width'],native=[min(measured),max(measured)],
                         cross=cross,bundle=site.bundle.identity,edges=len(gp['edges']),links=len(links)))
    return dict(rows=rows,lengths=lengths,issues=site.audit['issues'],parameters=generate().document['s_yard'])
