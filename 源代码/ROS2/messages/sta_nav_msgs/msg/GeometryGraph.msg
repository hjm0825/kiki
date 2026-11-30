# A reference coordinate frame and timestamp
std_msgs/Header header

# 3D spacial graph
sta_nav_msgs/Node[] nodes

# This vector should be the same length as nodes, above, and represents all the connecting nodes
sta_nav_msgs/Edge[] edges

sta_nav_msgs/Area[] areas