"""校验已封存的场景及其内嵌原生摘要。可迁移资料不要求另存未封存目录。"""
from editor_scenes import EditorScenes
from formal import digest,require
from site_map import SiteMap


def restore(state,snapshot,binding):
    archive = EditorScenes(state/'desktop/userdata',state/'scene-snapshots')
    scene = archive.restore(snapshot['scene_digest'])
    require(scene.configuration is not None and scene.scene_id==snapshot['scene_id']==binding['scene_id']
            and scene.name==snapshot['scene_name'],'场景没有封存或编号不符')
    raw = dict(snapshot)
    raw['scene_digest'] = raw.pop('native_scene_digest')
    expected = dict(schema=2,snapshot=raw,binding=binding)
    require(digest(scene.configuration)==digest(expected),'场景原生快照或配置与封存不符')
    site = SiteMap.for_scene(state,scene.map_path)
    require((snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256'])==
            (site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)
            and all(digest(snapshot[k])==digest(v) for k,v in site.snapshot_fields.items()),
            '归档地图或生成器漂移')
    return site,scene
