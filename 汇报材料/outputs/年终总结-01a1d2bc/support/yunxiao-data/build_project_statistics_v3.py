#!/usr/bin/env python3
"""Rebuild statistics from locally downloaded data plus explicit manual adjudications.
No network; does not modify inputs. User Q10 confirmed four alias mappings.
"""
import json, hashlib
from pathlib import Path
from collections import Counter, defaultdict
BASE=Path(__file__).resolve().parent
load=lambda name: json.loads((BASE/name).read_text())
manual=load('manual-issue-analysis.json'); personal=load('personal-workitems.json')
source={w['serial']:w for w in personal}
original=json.loads((BASE.parent/'project_rows.json').read_text())
# Classifications are manual decisions after reading the complete downloaded thread.
# V = explicit positive verification, B = verified mitigation under observation,
# R = explicitly reported solved without independent result, P = implemented pending next gate,
# A = diagnostic conclusion/no demonstrated defect; remaining U = unresolved.
labels={'V':'已验证解决','B':'已验证缓解，仍需观察','R':'明确报告解决，验证待补','P':'已实施，待进一步验证','A':'仅分析确认，未建立缺陷','U':'分析或方案形成，尚未闭环'}
judgments={
'SEMW-3641':('V',['23933715','24094789'],'同事完成速度规划补丁，测试明确验证已修复。','产品版本测试'),
'SEMW-3634':('V',['23785078','24035687'],'同事修改后2.0.0.6测试记录pass。','产品版本测试'),
'SEMW-3515':('V',['23558643','23861995'],'本人确认修复自测，测试组复验已解决。','产品版本测试'),
'SEMW-3647':('V',['23495231','24093349'],'同事修复并实车通过，后续测试再次确认。','产品版本测试及实车'),
'JLQN-619':('V',['23272497','23383456','24264269'],'本人开发自测，终试完成后现场明确可实现功能。','现场验证'),
'JLQN-799':('V',['23224942','23588487','23932276'],'task_id修复、中试后现场反馈手动介入情形不再原地旋转；范围限该场景。','现场有限场景验证'),
'SEMW-2756':('V',['21827999','21880409'],'删除异常地图边后测试确认可正常发任务。','地图调整后测试'),
'SEMW-2457':('V',['21321925'],'本人明确参数调整后测试绕障正常，长期运行仍需观察。','现场参数测试'),
'SEMW-2926':('V',['22417933','22446282','22489613'],'跨模块协议修改后明确测试重规划完成。','研发功能测试'),
'SEMW-3627':('B',['23633599','23722837'],'缩小碰撞范围后约20次未复现，明确仍跟踪偶现问题。','有限次数未复现'),
'SEMW-3374':('B',['22912360','23035416'],'修改跟点参数后暂未复现；未证明长期根因消除。','参数调整后观察'),
'SEMW-3403':('B',['23037990'],'回退镜像可解决当前现象，DDS根因仍未查清。','版本回退缓解'),
'SEMW-2896':('R',['22049231'],'本人称输入保护已加入且已修复，无独立测试记录。','本人修复声明'),
'SEMW-1836':('R',['19461292','19461490'],'本人给出时序及标记清除修改并确认已解决，缺具体复测记录。','本人解决声明'),
'SEMW-2731':('R',['21818357','21866123','21881924'],'规划心跳自测有输出，系统确认启用诊断；完整界面诊断验证尚待进行。','模块自测与系统启用声明'),
'SEMW-3762':('R',['23896223'],'本人明确先修改路网临时解决；代码修复为后续计划。','现场临时解决声明'),
'SEMW-3722':('P',['24038202'],'碰撞检查修改自测完成，仍在提测流程，未见现场复验。','本地自测通过，待提测'),
'SEMW-3822':('P',['23928331','24062456'],'短段处理同事已改并提交中试，取消任务分支也未全闭环。','补丁提测'),
'SEMW-3271':('P',['22650913','22910190'],'本人报告边界内规划4秒内且现场更新；识别与整体作业耗时未验证，包与该指标的对应未明确。','部分效果声明及换版'),
'SEMW-2871':('P',['22006817'],'现场路网本地自测通过，评论明确尚待终试后发现场。','本地自测通过，待终试'),
'SEMW-2872':('P',['22006252'],'现场路网本地自测通过，评论明确尚待终试后发现场。','本地自测通过，待终试'),
'SEMW-2629':('P',['21976227','22659495'],'功能开发完成，但现场规划路径异常，尚待二期地图重测。','本地仿真，现场受阻'),
'SEMW-1795':('P',['19397099','19398191'],'TF修复本地初测正常，仍要求上车持续测试。','本地初测通过，待实车'),
'SEMW-1793':('P',['20297409','20296110'],'本人说明已解决并提交deb，明确交测试，最终验证未见。','修复包提交测试'),
'SEMW-2379':('P',['21349444'],'路网已改，等待现场测试反馈。','配置已调整，待现场'),
'SEMW-2230':('P',['20918568'],'同事确认本人已配合改参数，等待验证。','参数已调整，待验证'),
'SEMW-1872':('P',['19489641'],'速度参数已改，测试效果仍待观察。','参数已调整，待验证'),
'JLQN-407':('P',['19733245','23711915'],'参数已部署，后续软件版本已发布但现场停运待升级测试。','部署/发布，待现场验证'),
'SEMW-3319':('A',['22828988','22827255'],'本人和现场均确认所查路径正常，未建立可修复缺陷。','诊断澄清')
}
# Formal display names agreed in user Q10; no raw source names overwritten.
alias={'Ashley':['SEMW-1836','SEMW-1795'],'深圳机场':['SEMW-1793'],'南斗六星':['JLQN-407'],'知匠':['SEMW-2379','JLQN-480'],'惠州胜宏':['SEMW-3805','SEMW-2733','SEMW-2459'],'中电科53所':['SEMW-3762'],'龙口':['SEMW-3865'],'协鑫':['SEMW-3722','SEMW-3858','SEMW-3822','SEMW-3536','SEMW-3271'],'天门稳健医疗':['SEMW-3731'],'中储粮':['SEMW-3210','SEMW-2871','SEMW-2872','SEMW-2642'],'成都士兰':['SEMW-3962','SEMW-3258','SEMW-2481'],'玉柴':['SEMW-2166'],'国茂':['SEMW-3319','SEMW-3255','SEMW-3183','SEMW-2367'],'荆门新宙邦':['SEMW-2629'],'航天16所':['SEMW-2457'],'立白':['SEMW-2425','SEMW-2140','SEMW-2139'],'凯波':['JLQN-619','JLQN-799','JLQN-491'],'华峰化学':['SEMW-2668'],'福景堂':['SEMW-3719'],'昆山沪光':['SEMW-3631'],'215防爆叉车项目':['SEMW-3374'],'美国AMS':['SEMW-3196'],'吉林化纤':['SEMW-2230'],'南通通威':['SEMW-2223'],'河北长安（河北赛美）':['JLQN-489'],'广州北自所':['JLQN-471'],'中美制药':['SEMW-1872']}
project_by_serial={s:name for name,ss in alias.items() for s in ss}
original_rename={'中科所':'中电科53所','荆州邦':'荆门新宙邦'}
original_names={original_rename.get(r[1],r[1]) for r in original}
records=[];excluded=[]
for w in manual:
 s=w['serial'];src=source[s]
 if w['contribution_strength']=='仅沟通':
  excluded.append({'serial':s,'reason':'本人仅转发/@协查或空评论，无实质分析/处理文本。','personal_comment_ids':w['personal_comment_ids']});continue
 internal=s not in project_by_serial
 if internal:assert all('自研' in x or '基线版本' in x for x in src['business_projects']),(s,src['business_projects'])
 name=project_by_serial.get(s,'内部研发与版本测试')
 code,ids,reason,scope=judgments.get(s,('U',w['evidence_comment_ids'],w['evidence_conclusion'],'无明确正向修复验证'))
 assert set(ids)<={c['id'] for c in src['all_comments']},(s,ids)
 r={**w,'normalized_project':name,'is_internal_test':internal,'result_code':code,'result_status':labels[code],'result_reason':reason,'result_scope':scope,'result_support_comment_ids':ids,'strict_verified_solution':code=='V','verified_mitigation':code=='B','explicit_solution_report_without_complete_verification':code=='R','counting_unit':'一条实质参与工作项记录；不是独立根因/功能数量','personal_comment_count':len(src['personal_comments'])}
 records.append(r)
assert len(records)==66
byproject=defaultdict(list)
for r in records:byproject[r['normalized_project']].append(r)
def summarize(name,rr):
 c=Counter(x['result_code'] for x in rr)
 return {'project':name,'is_internal_test':name=='内部研发与版本测试','analysis_handling_record_count':len(rr),'strict_verified_solution_record_count':c['V'],'verified_mitigation_record_count':c['B'],'reported_solution_pending_verification_record_count':c['R'],'implemented_pending_verification_record_count':c['P'],'analysis_only_no_defect_record_count':c['A'],'unclosed_record_count':c['U'],'records_with_solution_or_mitigation_statement_count':c['V']+c['B']+c['R'],'personal_comment_count':sum(x['personal_comment_count'] for x in rr),'serials':[x['serial'] for x in rr],'contribution_counts':dict(Counter(x['contribution_strength'] for x in rr))}
chart=sorted((summarize(n,rr) for n,rr in byproject.items() if n!='内部研发与版本测试'),key=lambda x:(-x['analysis_handling_record_count'],x['project']))
internal=summarize('内部研发与版本测试',byproject['内部研发与版本测试'])
gaps=[]
for row in original:
 name=original_rename.get(row[1],row[1])
 if name in byproject:continue
 gaps.append({'original_name':row[1],'normalized_name':name,'record_count':None,'chart_display':'未获取实质评论记录','reason':'海神唯一本人评论为空，不进入66条' if name=='海神' else '当前两库本人评论未匹配；不代表未参与或工作量为零','existing_user_confirmation':'原23项已由用户确认参与，保留统计缺口而非补零'})
relations=[{'id':'D01','type':'明确重复/合并跟踪','serials':['SEMW-3536','SEMW-3722'],'basis':[{'serial':'SEMW-3536','comment_id':'23637189','text':'与SEMW-3722是一个问题，建议关闭此单统一跟踪。'}],'deduplicate_allowed':True},
 {'id':'R01','type':'相同速度优化方案/关联修复','serials':['SEMW-3634','SEMW-3641'],'basis':[{'serial':'SEMW-3634','comment_id':'23766064','text':'参照SEMW-3641完成修复'}],'deduplicate_allowed':False,'reason':'两种症状分别验收；可归共性根因，但不能据此直接认定一个独立缺陷'},
 {'id':'R02','type':'相同项目及相同修复回复，疑似关联','serials':['SEMW-2871','SEMW-2872'],'basis':[{'serial':'SEMW-2871','comment_id':'22006817'},{'serial':'SEMW-2872','comment_id':'22006252'}],'deduplicate_allowed':False,'reason':'没有明确重复单或同根因声明'},
 {'id':'R03','type':'同项目时序/碰撞输入及显示关联','serials':['SEMW-1795','SEMW-1836'],'basis':[{'serial':'SEMW-1795','comment_id':'19397099'},{'serial':'SEMW-1836','comment_id':'19461292'}],'deduplicate_allowed':False,'reason':'前者TF输入同步、后者含显示时序及标记清除，不能完全合并'},
 {'id':'R04','type':'跨项目共性短段曲线点数不足','serials':['SEMW-3577','SEMW-3822'],'basis':[{'serial':'SEMW-3577','comment_id':'23423216'},{'serial':'SEMW-3822','comment_id':'23899949'}],'deduplicate_allowed':False,'reason':'不同现场/版本与独立事件，适合根因归类而非消除工作记录'}]
counts=Counter(r['result_code'] for r in records)
result={'version':'v3','inputs':{n:{'sha256':hashlib.sha256((BASE/n).read_bytes()).hexdigest()} for n in ['manual-issue-analysis.json','personal-workitems.json','project-name-reconciliation.json']},'alias_confirmation':'用户Q10确认：中科所=中电科53所，航天16所=16S，荆州邦=荆门新宙邦，成都泰治全部归成都士兰。','definitions':{'population':'69条含本人评论工作项，剔除3条仅沟通/空文本后66条；个人评论103条不是工作项数，不相加。','analysis_handling':'一条工作项有本人实质根因分析、方案、开发、自测或现场处置文本即计1条，不按评论条数计数。','strict_verified_solution':'V：完整线程中有明确实施措施及正向测试/现场验证结果，当前观察范围内未被后文否定；不要求一定本人编码，个人角色另列。','B':'实际措施后暂未复现或回退缓解，但根因/长期稳定性仍未闭环。','R':'明确报告已解决/临时解决或功能启用，但欠缺对应完整验证记录；不纳入严格已验证解决数。','P':'已修改/处置甚至本地自测通过，但明确还在等待提测、终试、现场或整体验证；不计严格已验证解决。','A':'分析后未建立缺陷或确认运行符合任务，仅算分析记录。','U':'只定位/提出方案、等待其他模块、复现或仍有范围冲突。','status_field':'已关闭/已修复状态不参与推断；只看评论证据。','deduplication':'66为记录数；仅1对明确重复单可合并为65个去重跟踪单元，65仍不是已查清的独立问题/根因总数。'},'summary':{'all_personal_workitems':69,'substantive_records':66,'excluded_only_communication_records':len(excluded),'external_project_records':sum(len(rr) for n,rr in byproject.items() if n!='内部研发与版本测试'),'external_projects_with_substantive_records':len(chart),'internal_test_records':internal['analysis_handling_record_count'],'strict_verified_solution_records':counts['V'],'status_counts':{labels[k]:counts[k] for k in labels},'original23_projects_with_substantive_records':sum(n in byproject for n in original_names),'original23_statistics_gaps':len(gaps),'verified_unique_root_cause_count':None,'units_after_confirmed_duplicate_pair_only':65},'chart_recommendation':{'type':'按项目排序的横向条形图，总长度=分析处理记录数，用颜色区分结果；内部测试另列。','series':['已验证解决','已验证缓解，仍需观察','明确报告解决，验证待补','已实施，待进一步验证','分析或方案形成，尚未闭环','仅分析确认，未建立缺陷'],'short_title':'各项目分析处理记录与验证结果','footnote_for_notes':'记录不等于独立问题；没有评论的原项目不填零。部分已验证修复由同事实施，本人贡献为根因分析或方案。'},'per_project_chart_data':chart,'internal_test_summary':internal,'main_category_distribution':[{'category':k,'record_count':v,'percentage':round(v/66*100,2)} for k,v in Counter(r['main_category'] for r in records).most_common()],'external_category_distribution':dict(Counter(r['main_category'] for r in records if not r['is_internal_test'])),'internal_category_distribution':dict(Counter(r['main_category'] for r in records if r['is_internal_test'])),'original23_statistics_gaps':gaps,'duplicate_and_related_groups':relations,'excluded_records':excluded,'records':records}
(BASE/'project-statistics-v3.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result['summary'],ensure_ascii=False,indent=2))
