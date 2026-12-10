#pragma once

#include <cstddef>

namespace gp_core {
struct SourceLocation {
  const char* function_name;
  const char* file_name;
  std::size_t line_number;
};
}  // namespace gp_core

#define GP_SOURCE_LOCATION ::gp_core::SourceLocation{__func__, __FILE__, __LINE__}
