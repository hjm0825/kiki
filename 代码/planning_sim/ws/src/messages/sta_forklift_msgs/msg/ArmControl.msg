std_msgs/Header header	#消息头	

uint8 control_type  #控制类型 0紧急停止  1叉臂控制 

bool pitch_enable  #叉臂控制使能 false代表不进行控制
uint16 arm_pitch  #叉臂俯仰角度，单位度*100
uint8 arm_pitch_speed  #叉臂俯仰速度 1低速  2中速  3高速

bool vertical_enable  #叉臂控制使能
uint16 arm_vertical  #叉臂上下位置，单位mm*10
uint8 arm_vertical_speed  #叉臂上下速度 1低速  2中速  3高速

bool horizontal_enable  #叉臂控制使能
uint16 arm_horizontal  #叉臂左右位置，单位mm*10
uint8 arm_horizontal_speed  #叉臂左右速度 1低速  2中速  3高速
