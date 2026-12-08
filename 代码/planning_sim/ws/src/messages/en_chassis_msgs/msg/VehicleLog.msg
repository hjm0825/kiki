uint8 mode_set #运动模式 Mode=0：普通(后轮不转前轮转)；1：原地（4轮同心）；2：停车（4轮X）
int8  angle_set #角度，左-90，右90
int16 speed_set #RPM ，4096时紧急制动

uint8 mode_get
int8  angle_get
int16 speed_get