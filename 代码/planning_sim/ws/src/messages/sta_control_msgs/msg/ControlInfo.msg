std_msgs/Header header #消息头 

int16 walk_motor_speed #行进电机转速 RPM、前进为正，后退为负
uint16 walk_motor_current #行进电机电流 放大 10 倍传输
uint16 walk_motor_voltage #行进电机电压 放大 10 倍传输
float32 walk_motor_throttle #行进电机油门 单位V ，精确到0.001V

uint8 speed_lock_status #差速锁状态 "
#0:关      
#1:修正车轮角度     
#2:停止 9KW 电机运转     
#3:启动差速锁  
#4:开启 9KW 电机运转       
#5:开(差速锁流程执行完成)"

int16 wheel_angle #车轮角度 -30～+30度范围，放大10倍传输

int16 spay_motor_speed #喷洒电机转速 RPM、前进为正，后退为负
uint16 spray_motor_current #喷洒电机电流 放大 10 倍传输
uint16 spray_motor_voltage #喷洒电机电压 放大 10 倍传输

uint8 right_spray_position #右喷杆位置 10-150,单位：mm
uint8 middle_spray_position #中喷杆位置 10-190,单位：mm
uint8 left_spray_position #左喷杆位置 10-150,单位：mm

uint16 pyxides_height #药箱高度 0-720，单位：mm
