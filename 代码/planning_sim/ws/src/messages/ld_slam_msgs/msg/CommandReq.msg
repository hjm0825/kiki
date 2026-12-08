uint8 CMD_FINISH=0
uint8 CMD_CANCEL=1
uint8 CMD_GEN_ALL=2
uint8 CMD_GEN_LAS=3
uint8 CMD_GEN_OCT=4
uint8 CMD_GEN_TILE=5
uint8 CMD_GEN_POTREE=6
uint8 CMD_UPDATE_AREA=10
uint8 CMD_GEN_BLOCKMAP=7

std_msgs/Header header
uint8 cmd
string[] args