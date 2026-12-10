std_msgs/Header header	#消息头	
bool selfcheck_cmd	#自检指令	ture：开启自检；fasle：不进行自检

uint8 mode_change	 #车辆模式修改	"
#[0]:停止模式: 0:否,1:是;   
#[1]:植保模式: 0:否,1:是;  
#[2]:插秧模式: 0:否,1:是;
#[3]:转运模式:0:否,1:是;
#[4]:施肥模式:0:否,1:是;
#[5]:中耕培土模式:0:否,1:是;
#[6]:覆膜作业模式:0:否,1:是;
#[7]:轧麦模式:0:否,1:是"

bool led_control	#大灯控制	#ture：开灯；fasle：关灯
bool warning_control	#喇叭控制	ture：鸣响；fasle：不响
