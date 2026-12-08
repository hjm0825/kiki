# route_map_server

## 简介

route_map_server 是地图服务节点，提供地图矢量数据，矢量数据具有实时性，可以实时更新。

切换地图必须重启节点。

## 接口

### 输入

#### 文件

- 地图名

  格式：文本文件，第一行为地图名

  /opt/leador/maps/last_map.txt

- 矢量数据

  格式：geojson

  /opt/leador/maps/${地图名}/shapefile/map.json

### 输出

#### 主题

- /json_route_map

#### 服务

- /callroutemap


