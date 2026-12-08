std_msgs/Header header

# 电池状态1：单体电压; 电压值分辨率0.001，例如：实际电压 = CELL[i] * 0.001 V
uint16[12] cell

# 电池状态2：电压统计和电流信息
uint16 max_voltage          # 最大单体电压
uint16 min_voltage          # 最小单体电压
uint16 max_voltage_pos      # 最大电压位置
uint16 min_voltage_pos      # 最小电压位置
uint16 voltage_diff         # 电压差
uint16 avrg_voltage         # 平均单体电压
uint16 totl_voltage         # 总电压（分辨率0.1）
uint16 charge_cur           # 充电电流（分辨率0.1 A）
uint16 discharge_cur        # 放电电流（分辨率0.1 A）
uint16 soc                  # 荷电状态（分辨率0.01 %）

# 电池状态3：温度信息; 温度分辨率0.1 °C
uint16[6] temperature       # 温度传感器1-6
uint16 max_temp             # 最高温度
uint16 min_temp             # 最低温度
uint16 avrg_temp            # 平均温度
uint16 envirmnt_temp        # 环境温度

# 保留字段
uint8 hold_on