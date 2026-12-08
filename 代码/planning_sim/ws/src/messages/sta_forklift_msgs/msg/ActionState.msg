std_msgs/Header header	#消息头	

uint16 arm_pitch  #叉臂目标俯仰角度，单位度*100
uint8 arm_pitch_state  #叉臂俯仰执行状态 0未知 1下降中  2上升中  3执行到位

uint16 arm_vertical  #叉臂上下目标位置，单位mm*10
uint8 arm_vertical_state  #叉臂上下执行状态 0未知 1下降中  2上升中  3执行到位

uint16 arm_horizontal  #叉臂左右目标位置，单位mm*10
uint8 arm_horizontal_state  #叉臂左右执行状态 0未知 1左移中  2右移中  3执行到位
