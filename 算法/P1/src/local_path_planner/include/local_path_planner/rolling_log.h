#pragma once

#include <fcntl.h>
#include <sys/stat.h>

#include <chrono>  // 新增：现代C++时间库
#include <ctime>
#include <filesystem>  // 新增：C++17文件系统库，替换部分系统调用
#include <fstream>
#include <iomanip>  // 新增：格式化输出
#include <iostream>
#include <sstream>
#include <string>
#include <vector>
#include <rclcpp_lifecycle/lifecycle_node.hpp>

// 删除：using namespace std;  // 不推荐在头文件中使用
// 改为使用std命名空间
#include <rclcpp/rclcpp.hpp>  // 新增：ROS2支持，用于日志记录

namespace local_path_planner {
class RollingLog {
 public:
  RollingLog();
  // 新增：ROS2构造函数，接收节点指针用于日志记录
  explicit RollingLog(std::shared_ptr<rclcpp::Node> node);  // 新增：explicit防止隐式转换
  ~RollingLog();

  // 初始化函数
  void init(const std::string& folderName, const std::string& fileName,
            float maxFileSize, int maxFiles);

  // 写入记录
  void write(const std::vector<double>& record);
  void closeLogFile();

  // 设置函数
  void setFileName(const std::string& folderName, const std::string& fileName);
  void setMaxFiles(const int& maxFiles);
  void setMaxFileSize(const float& maxFileSize);
  void setHeader(const std::string& header);

  // 获取日期时间字符串
  std::string getDateTimeStr();
  
  // 添加缺失的函数声明（根据编译错误）
  void setNode(std::shared_ptr<rclcpp::Node> node);
  std::string getCurrentLogInfo() const;
  bool isWritable() const;
  std::string getLogFolder() const;
  
  // 可选：添加其他可能需要的公共函数
  void log(const std::string& message);
  void clear();
  void enableWriting(bool enable);
  explicit RollingLog(std::shared_ptr<rclcpp_lifecycle::LifecycleNode> node);
 private:
  void openLogFile();
  void rollLogFiles();

  // 将buildFileName改为const成员函数
  std::string buildFileName(const int& fileNumber = 0) const;  // 添加const限定符

  void createLoggingFolder(const std::string& folderName);
  std::shared_ptr<rclcpp_lifecycle::LifecycleNode> node_;
 private:
  // 文件流
  std::ofstream m_file;  // 明确使用std::
  size_t m_fileSize;
  size_t m_maxFileSize;
  int m_maxFiles;
  std::string m_folder;
  std::string m_fileExt;
  std::string m_fileNameNoExt;
  std::string m_header;
  bool m_firstWrite;

  // 新增：ROS2节点指针，用于日志记录
  std::shared_ptr<rclcpp::Node> m_node;  // 新增：ROS2节点指针
  bool m_writable = false;  // 新增：是否可写标志
};
}  // namespace local_path_planner