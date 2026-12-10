#include <local_path_planner/rolling_log.h>

#include <chrono>      // 修改：使用现代C++时间库
#include <ctime>       // 修改：保留C时间库用于兼容
#include <filesystem>  // 修改：使用C++17文件系统库替代系统调用
#include <iomanip>
#include <iostream>      // 修改：保留标准输出用于错误
#include <sstream>       // 修改：字符串流
#include <system_error>  // 新增：系统错误处理
#include <glog/logging.h>
namespace local_path_planner {
const size_t MB = 1048576;  // 1024 * 1024
RollingLog::RollingLog()
    : m_fileSize(0),
      m_maxFileSize(0),
      m_maxFiles(0),
      m_firstWrite(true),
      m_node(nullptr)  // 初始化节点指针
{}

RollingLog::RollingLog(std::shared_ptr<rclcpp::Node> node)  // 新增：ROS2构造函数
    : m_fileSize(0),
      m_maxFileSize(0),
      m_maxFiles(0),
      m_firstWrite(true),
      m_node(node)  // 设置节点指针
{
  if (m_node) {
	  LOG(INFO) << "RollingLog initialized with ROS2 node";
  }
}

void RollingLog::init(const std::string& folderName,
                      const std::string& fileName,  // 修改：使用std::
                      float maxFileSize, int maxFiles) {
  m_fileSize = 0;
  m_maxFiles = maxFiles;
  m_firstWrite = true;
  createLoggingFolder(folderName);
  setFileName(folderName, fileName);
  setMaxFileSize(maxFileSize);

  if (m_node) {
	  LOG(INFO) << "RollingLog initialized: folder=" << folderName << ", file=" << fileName << ", maxSize=" << std::fixed << std::setprecision(2) << maxFileSize << "MB, maxFiles=" << maxFiles;
  }
}

RollingLog::~RollingLog() { closeLogFile(); }

RollingLog::RollingLog(std::shared_ptr<rclcpp_lifecycle::LifecycleNode> node) : node_(node) {}


void RollingLog::write(const std::vector<double>& record)  // 修改：使用std::
{
  if (m_firstWrite || !m_file.is_open()) {
    openLogFile();
    m_firstWrite = false;
  } else if (m_maxFiles > 0 && m_fileSize > m_maxFileSize) {
    rollLogFiles();
  }

  if (record.size() > 0) {
    // 使用C++11 chrono获取当前时间
    auto now = std::chrono::system_clock::now();
    auto in_time_t = std::chrono::system_clock::to_time_t(now);
    std::tm* pnow = std::localtime(&in_time_t);

    int year = pnow->tm_year + 1900;
    int mon = pnow->tm_mon + 1;
    int mday = pnow->tm_mday;
    int hour = pnow->tm_hour;
    int min = pnow->tm_min;
    int sec = pnow->tm_sec;

    size_t bytesFront = m_file.tellp();

    // 写入日期时间
    m_file << year << std::setfill('0') << std::setw(2) << mon
           << std::setfill('0') << std::setw(2) << mday << ",";
    m_file << std::setfill('0') << std::setw(2) << hour << std::setfill('0')
           << std::setw(2) << min << std::setfill('0') << std::setw(2) << sec
           << ",";

    // 写入记录数据
    for (size_t i = 0; i < record.size(); ++i)  // 修改：使用size_t
    {
      m_file << std::fixed << std::setprecision(6)
             << record[i];  // 修改：格式化浮点数
      if (i < record.size() - 1) {
        m_file << ",";
      }
    }
    m_file << std::endl;

    size_t bytesRear = m_file.tellp();
    m_fileSize += bytesRear - bytesFront;
    m_file.flush();
  }
}

void RollingLog::closeLogFile() {
  if (m_file.is_open()) {
    m_file.close();
    m_fileSize = 0;
  }
}

void RollingLog::setFileName(const std::string& folderName,
                             const std::string& fileName)  // 修改：使用std::
{
  m_folder = folderName;

  // 分离文件名和扩展名
  size_t dotPos = fileName.find_last_of('.');
  if (dotPos != std::string::npos) {
    m_fileNameNoExt = fileName.substr(0, dotPos);
    m_fileExt = fileName.substr(dotPos + 1);
  } else {
    m_fileNameNoExt = fileName;
    m_fileExt = "csv";  // 默认扩展名
  }

  m_file.close();
  m_firstWrite = true;
}

void RollingLog::setMaxFiles(const int& maxFiles) { m_maxFiles = maxFiles; }

void RollingLog::setMaxFileSize(const float& maxFileSize) {
  size_t max_fileSize = static_cast<size_t>(maxFileSize * MB);
  m_maxFileSize = std::max(max_fileSize,
                           static_cast<size_t>(10000));  // 修改：移除多余的括号
}

void RollingLog::setHeader(const std::string& header)  // 修改：使用std::
{
  m_header = "Date,Time,";
  m_header += header;
}

void RollingLog::rollLogFiles() {
  m_file.close();

  std::string lastFileName = buildFileName(m_maxFiles - 1);

  // 使用C++17文件系统库删除文件
  if (std::filesystem::exists(lastFileName)) {
    std::error_code ec;
    if (!std::filesystem::remove(lastFileName, ec)) {
      if (m_node) {
		  LOG(WARNING) << "Failed to remove file: " << lastFileName << ", error: " << ec.message();
      }
    }
  }

  for (int fileNumber = m_maxFiles - 2; fileNumber >= 0; --fileNumber) {
    std::string currentFileName = buildFileName(fileNumber);
    std::string nextFileName = buildFileName(fileNumber + 1);

    if (std::filesystem::exists(currentFileName)) {
      std::error_code ec;
      std::filesystem::rename(currentFileName, nextFileName, ec);
      if (ec) {
        if (m_node) {
			LOG(WARNING) << "Failed to rename " << currentFileName << " to " << nextFileName << ", error: " << ec.message();
        }
      }
    }
  }

  openLogFile();
  m_firstWrite = false;

  if (m_node) {
	  LOG(INFO) << "Rolled log files, new file: " << buildFileName();
  }
}

void RollingLog::openLogFile() {
  std::string fileName = buildFileName();
  m_file.open(fileName, std::ios::out | std::ios::app);
  if (!m_file.is_open()) {
    std::string error_msg = "Could not open " + fileName;
    if (m_node) {
		LOG(ERROR) << error_msg;
    } else {
      std::cerr << error_msg << std::endl;
    }
    // 删除：exit(1);  // 不推荐在库函数中退出程序
    return;  // 改为返回，让调用者处理错误
  }

  m_file.seekp(0, std::ios::end);
  m_fileSize = m_file.tellp();

  if (0 == m_fileSize && !m_header.empty()) {
    m_file << m_header << std::endl;
    m_fileSize = m_header.size() + 1;  // +1 for newline
  }
}

// rolling_log.cpp
// 修改buildFileName函数，添加const限定符
std::string RollingLog::buildFileName(const int& fileNumber) const {  // 添加const
  std::stringstream filename;
  if (fileNumber == 0) {
    filename << m_folder << "/" << m_fileNameNoExt << "." << m_fileExt;
  } else {
    filename << m_folder << "/" << m_fileNameNoExt << "_" << fileNumber << "."
             << m_fileExt;
  }
  return filename.str();
}

void RollingLog::createLoggingFolder(
    const std::string& folderName)  // 修改：使用std::
{
  if (folderName.empty()) {
    return;
  }

  // 使用C++17文件系统库创建目录
  std::error_code ec;
  bool created = std::filesystem::create_directories(folderName, ec);

  if (created) {
    if (m_node) {
		LOG(INFO) << "Created log directory: " << folderName;
    }
  } else if (ec) {
    if (m_node) {
		LOG(WARNING) << "Failed to create directory " << folderName << ", error: " << ec.message();
    }
  }
}

std::string RollingLog::getDateTimeStr()  // 修改：返回类型
{
  auto now = std::chrono::system_clock::now();
  auto in_time_t = std::chrono::system_clock::to_time_t(now);

  std::stringstream ss;
  ss << std::put_time(std::localtime(&in_time_t), "%Y%m%d_%H%M%S");
  return ss.str();
}

// 新增：设置节点指针
void RollingLog::setNode(std::shared_ptr<rclcpp::Node> node) { m_node = node; }

// 新增：获取当前日志文件信息
std::string RollingLog::getCurrentLogInfo() const {
  std::ostringstream info;
  info << "Current log: " << buildFileName() << ", size: " << m_fileSize
       << " bytes"
       << ", max size: " << m_maxFileSize << " bytes"
       << ", max files: " << m_maxFiles;
  return info.str();
}

// 新增：检查日志文件是否可写
bool RollingLog::isWritable() const {
  return m_file.is_open() && m_file.good();
}

// 新增：获取日志文件夹路径
std::string RollingLog::getLogFolder() const { return m_folder; }
}  // namespace local_path_planner
