std_msgs/Header header	#消息头	
string device_name	#车辆代号	只有两个值：unknow device 和 General Agricultural Mobile Platform 

uint8 selfcheck_info	
#自检状态	
#0:无故障
#1:喷雾压力传感器数据异常
#2:药箱液位传感器数据异常
#3:左喷杆角度反馈数据异常
#4:右喷杆角度反馈数据异常                          
#5:车轮角度控制反馈数据异常
#6:喷杆高度反馈数据异常             
#7:转向油缸反馈数据异常                              
#8:水泵电机转速数据异常(植保机取消)
#9: 9KW 电机过流                          
#10:  9KW 电机短路                                        
#11:动力电池充电过温   
#12:动力电池充电故障                  
#13: 动力电池放电故障                                    
#14: 2.5KW 电机过流  
#15:  2.5KW 电机短路                   
#16: 主控模块与动力电池模块通讯异常        
#17:主控模块与 9KW 电机模块通讯异常
#18:主控模块与 2.5KW 电机模块通讯异常                         
#19:主控模块与车控模块通讯异常

uint8 work_uinit	#作业单元	0:无作业单元     1:喷洒作业单元     2:施肥作业单元      3:插秧作业单元
string car_sn	#车架	如：SN：52148234
string producte_data	#出厂日期	0位补全格式，如：2018/02/05
bool power_on	#上电状态	true:上电   false:未上电
