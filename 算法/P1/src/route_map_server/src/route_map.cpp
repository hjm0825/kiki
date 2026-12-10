#include "route_map.h"
#include <glog/logging.h>
#include <fstream>
#include <cmath>
#include <geometry_msgs/msg/point.hpp>
#include <geo_lib/geo_ulti.h>

RouteMap::RouteMap(std::string map_name, std::string path)
{
    _map.name = map_name;
    _map.source_exist = false;
    _map.loaded = false;
    _map.source_path = path;

    // 如果地图文件存在，记录修改时间并立即解析
    if (std::filesystem::exists(path))
    {
        _map.last_modified = std::filesystem::last_write_time(_map.source_path);
        _map.source_exist = true;
        auto data = _parser.parseFromFile(_map.source_path);
        if (data)
        {
            _map.data = std::move(data.value());
            _map.loaded = true;
        }
        else
        {
            _map.error = _parser.getLastError();
        }
    }
    else
    {
        _map.error = "[route_map_server]: 地图文件不存在: " + path;
        LOG(ERROR) << _map.error;
    }
}

RouteMap::~RouteMap()
{
}

RouteMapData &RouteMap::getMapData()
{
    return _map.data;
}

std::string RouteMap::getMapName()
{
    return _map.name;
}

bool RouteMap::isLoaded()
{
    return _map.loaded;
}

std::string RouteMap::getError()
{
    return _map.error;
}

void RouteMap::checkFileChange()
{
    bool file_exist = std::filesystem::exists(_map.source_path);
    bool map_is_changed = false;

    // Map file deleted
    if (!file_exist && _map.source_exist)
    {
        _map.data = RouteMapData();
        _map.loaded = false;
        _map.error = "[route_map_server]: 地图文件已删除: " + _map.source_path.string();
        LOG(WARNING) << _map.error;
    }
    // Map file created
    else if (file_exist && !_map.source_exist)
        map_is_changed = true;
    // Map file modified
    else if (file_exist && _map.source_exist)
    {
        auto map_file_time = std::filesystem::last_write_time(_map.source_path);
        if (map_file_time != _map.last_modified)
        {
            _map.last_modified = map_file_time;
            map_is_changed = true;
        }
    }

    _map.source_exist = file_exist;

    // 文件有变更（新建或修改），重新解析地图
    if (map_is_changed)
    {
        auto data = _parser.parseFromFile(_map.source_path);
        if (data)
        {
            _map.data = std::move(data.value());
            _map.loaded = true;
            _map.error.clear();
        }
        else
        {
            _map.loaded = false;
            _map.error = _parser.getLastError();
        }
    }
}
