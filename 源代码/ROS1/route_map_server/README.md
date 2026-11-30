# route_map_server

## 简介

**路网地图服务**，将geojson格式的路网文件解析成ros消息形式的路网数据供其他节点使用

## 使用方法

支持服务请求和消息订阅的方式获取地图数据，推荐在程序初始化时请求地图数据，同时订阅地图数据，以便地图变化时获取变化后的地图数据

### 消息订阅

主题： **/json_route_map**  
消息类型： sta_nav_msgs::GeometryGraph  

```yaml
std_msgs/Header header
    uint32 seq
    time stamp
    string frame_id
sta_nav_msgs/Node[] nodes #点
    string id
    string name
    uint16 num
    geometry_msgs/Point point
        float64 x
        float64 y
        float64 z
    geometry_msgs/Point gpspoint
        float64 x
        float64 y
        float64 z
    geometry_msgs/Quaternion orientation
        float64 x
        float64 y
        float64 z
        float64 w
    geometry_msgs/Quaternion gpsorientation
        float64 x
        float64 y
        float64 z
        float64 w
    sta_nav_msgs/PointLimit limit
        uint16 id
        string name
        bool direct_fix
        uint16 task_id
        float64 offset
        float64 startdelay
        float64 enddelay
        string pointtype
    sta_nav_msgs/SelfDefine[] other
        string key
        string value
sta_nav_msgs/Edge[] edges # 边
    string id
    string name
    uint16 start_node_id
    uint16 end_node_id
    string start_id
    string end_id
    float64 weight
    float64 roadwidth
    float64 radius
    int32 type
    geometry_msgs/Point[] points
        float64 x
        float64 y
        float64 z
    geometry_msgs/Quaternion[] orientations
        float64 x
        float64 y
        float64 z
        float64 w
    float64[] params
    sta_nav_msgs/NavLimit limit
        uint16 id
        string name
        uint8 plan_type
        uint8 control_type
        uint8 direct
        uint8 chassistype
        uint8 obstype
        uint8 left_lanenum
        uint8 right_lanenum
        float64 lanewidth
        uint8 runtype
        float64 maxthrottle
        float64 minthrottle
        float64 maxbrake
        float64 minbrake
        float64 maxsteer
        float64 minsteer
        uint8 maxgear
        uint8 mingear
        float64 maxspeed
        float64 minspeed
        float64 maxtheta
        float64 mintheta
        float64 rotatevel
        float64 xy_tolerance
        float64 theta_tolerance
        float64 slowdis
        float64 followdis
        float64 obscost
        float64 obstime
        float64 replantime
        string pathfile
        string type
        string linetype
        sta_nav_msgs/SelfDefine[] other
            string key
            string value
sta_nav_msgs/Area[] areas # 区域
    string id
    string name
    string category
    float64 safety_distance
    float64 height
    uint16 stage
    uint16 type
    geometry_msgs/Point[] points
        float64 x
        float64 y
        float64 z
    geometry_msgs/Quaternion[] orientations
        float64 x
        float64 y
        float64 z
        float64 w
    sta_nav_msgs/SelfDefine[] other
        string key
        string value
```

### 服务请求

主题： **/callroutemap**  
服务类型： route_map_server::GetRouteMap  

```
int64 responsetype
string shpfiledir
---
sta_nav_msgs/GeometryGraph routemap
```

请求时默认参数即可，无需赋值responsetype和shpfiledir