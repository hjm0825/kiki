uint8           gnss_flag             #/*gnss flag 0~5*/
uint8           gnss_system_statue    #/*gnss system statur 4 all */
float64[10]     nav_info              #/*avpt */
float64[6]      imu_info              #/*gyr-acc*/
uint16          gnss_week             #/*gnss-week*/
uint8           gnss_num              #/*gnss-num*/
float64[9]      nav_std               #/*avp-std*/
uint8           sys_flag              #/*sys-flag  16 15*/
uint8           od_flag               #/*od flag*/
float64         nav_vel               #/*nav vel*/
uint8           rtk_age               #/*rtk age*/
float64         dev_tpt               #/*device tmperture*/
std_msgs/Header header                #/*header ipos3msg\0*/