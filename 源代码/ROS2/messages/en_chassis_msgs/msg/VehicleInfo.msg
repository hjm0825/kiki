# 消息头
std_msgs/Header header

# 控制信息; Mode=0：普通(后轮不转前轮转); Mode=1：原地（4轮同心）; Mode=2：停车（4轮X）
uint8 mode
int8 angle
int16 speed

# 角度传感器状态（轮胎角度 = ANGLE_SENSOR1 / 100 度）
int16 angle_sensor1
int16 angle_sensor2
int16 angle_sensor3
int16 angle_sensor4

# 轮毂电机状态1; 电流 = CURRENT_M1 * 0.01 A; 轮速 = SPEED_M1 RPM
int16 current_m1
int16 current_m2
int16 current_m3
int16 current_m4
int16 speed_m1
int16 speed_m2
int16 speed_m3
int16 speed_m4

# 轮毂电机状态2; 轮胎产生的位移 = PULSES_M1 / 90 * 轮毂周长; 轮毂周长: 0.7873
int32 pulses_m1
int32 pulses_m2
int32 pulses_m3
int32 pulses_m4

# 运动控制状态; 转弯半径 = Rc cm; 转弯角速度 = Wr * 0.00001 rad/s
uint16 rc
int32 wr

# 保留字段
uint8 hold_on