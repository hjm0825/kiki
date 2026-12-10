std_msgs/Header   header    #消息头 
uint8 battery_count    #电池总数量 0-8

uint8[8] battery_stattus
uint16[8] battery_voltage   #电池电压 电压信息,单位：mV
uint16[8] battery_temprature    #电池温度 温度，放大100倍传输
uint8[8] power_left     #电池剩余电量 RSOC 剩余电量: 单位:%
