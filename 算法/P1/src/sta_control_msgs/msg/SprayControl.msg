std_msgs/Header header	#消息头	

int16 spray_motor_speed	#喷洒电机速度控制	正转为正，反转为负
uint8 spray_motor_aacc	#喷洒电机加速率控制	1 对应 0.1s,最大 25.5s
uint8 spray_motor_dacc	#喷洒电机减速率控制	1 对应 0.1s,最大 25.5s

uint8 right_spray_position_set	#右喷杆位置设置	10-150,单位：mm
uint8 middle_spray_position_set	#中喷杆位置设置	10-190,单位：mm
uint8 left_spray_position_set	#左喷杆位置设置	10-150,单位：mm

uint8 right_spray_direction_set	#右喷杆方向设置	0:保持不变    1:左移    2:右移
uint8 middle_spray_direction_set	#中喷杆方向设置	0:保持不变    1:上移    2:下移
uint8 left_spray_direction_set	#左喷杆方向设置	0:保持不变    1:左移   2:右移

uint8 spray_switch_control	 #喷洒开关控制	
#0:左、中、右喷杆全关            
#1:左喷杆开,右、中喷杆关          
#2:右喷杆开,左、中喷杆关
#3:中喷杆开,左、右喷杆关        
#4:左、中喷杆开,右喷杆关         
#5:右、中喷杆开,左喷杆关
#6:左、右喷杆开,中喷杆关         
#7:左、中、右喷杆全开

bool multi_switch_control	#混动伐控制	true：开   fasle：关
