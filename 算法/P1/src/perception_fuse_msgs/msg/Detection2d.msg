std_msgs/Header header	#消息头	
uint32                          id # 障碍物id
string                          label # 障碍物标签
float32                         score # 得分
#geometry_msgs/Pose2D center #中心点位置
sensor_msgs/Image               roi_image # 带框的图片
int32                           x           # X 中心点坐标
int32                           y           # Y 中心点坐标

int32                           width       # 宽
int32                           height      # 长
float32                         angle       # 角度