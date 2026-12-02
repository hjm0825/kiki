uint8 RUN_STATE_IDLE=0
uint8 RUN_STATE_GEN_LAS=1
uint8 RUN_STATE_GEN_OCT=2
uint8 RUN_STATE_GEN_TILE=3
uint8 RUN_STATE_GEN_POTREE=4
uint8 RUN_STATE_BLOCKMAP=5

std_msgs/Header header
string map
uint8 state
uint8 progress