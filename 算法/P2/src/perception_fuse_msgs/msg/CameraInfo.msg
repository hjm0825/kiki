std_msgs/Header header	#消息头	
uint32                          id # 第几号相机  通过第几号相机读取相机对应的参数，内参外参畸变
sensor_msgs/Image source_img #相机的原始图片
Detection2d[] detections #相机的检测结果
 



