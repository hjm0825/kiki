std_msgs/Header header	#消息头	

uint16 arm_pitch  #叉臂俯仰角度，单位度*100

uint16 arm_vertical  #叉臂上下位置，单位mm*10

uint16 arm_horizontal  #叉臂左右位置，单位mm*10

bool arm_left_top  #左侧叉尖传感器触发情况

bool arm_left_bottom  #左侧到位传感器触发情况

bool arm_right_top  #右侧叉尖传感器触发情况

bool arm_right_bottom  #右侧到位传感器触发情况