std_msgs/Header header	#消息头	
float64 lat	#纬度	北纬，单位：度
float64 lon	#经度	东经，单位：度
float32 speed	#速度	单位：km/h
float32 direction	#航向	真北参照系
int16 stn_id	#参考站号	基准站编号
float32 distance	#距离 参考站 斜距	单位：m
float32 dis_in_north	#X 方向平距	+表示在 参考站 北方向;  -表示在 参考站 南方向
float32 dis_in_east	#Y 方向平距:	+表示在 参考站 东方向;  -表示在 参考站 西方向
float32 heading	#方向角	单位：度
float32 pitch	#俯仰角	单位：度
float32 roll	#横滚角	单位：度
int16 sat_cnt	#卫星数	
int16 loc_status	#解算状态	0:无效解;  1:单点定位解;  2:伪距差分;  4:固定解;  5:浮动解
