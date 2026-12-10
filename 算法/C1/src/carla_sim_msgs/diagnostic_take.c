/* ET7-only serialized receive with actual middleware publisher GID.
 * The caller holds the existing rclpy subscription handle for the entire call.
 * ROS structs stay on the C side; no guessed ctypes layout or extra node. */
#include <rcl/rcl.h>
#include <rcl/error_handling.h>
#include <rmw/serialized_message.h>
#include <string.h>

size_t et7_gid_size(void) { return RMW_GID_STORAGE_SIZE; }

int et7_take(const void * subscription, unsigned char * bytes, size_t capacity,
             size_t * length, unsigned char * gid, size_t gid_capacity)
{
  if (!subscription || !bytes || !length || !gid || gid_capacity != RMW_GID_STORAGE_SIZE) {
    return -1;
  }
  *length = 0;
  rmw_serialized_message_t message = rmw_get_zero_initialized_serialized_message();
  rcutils_allocator_t allocator = rcutils_get_default_allocator();
  if (rmw_serialized_message_init(&message, 0, &allocator) != RMW_RET_OK) {
    rcl_reset_error();
    return -2;
  }
  rmw_message_info_t info = rmw_get_zero_initialized_message_info();
  rcl_ret_t rc = rcl_take_serialized_message(
    (const rcl_subscription_t *) subscription, &message, &info, NULL);
  int result = 0;
  if (rc == RCL_RET_OK) {
    if (message.buffer_length > capacity) {
      result = -3;  /* Consumed but explicitly rejected as oversized. */
    } else {
      memcpy(bytes, message.buffer, message.buffer_length);
      memcpy(gid, info.publisher_gid.data, RMW_GID_STORAGE_SIZE);
      *length = message.buffer_length;
      result = 1;
    }
  } else if (rc != RCL_RET_SUBSCRIPTION_TAKE_FAILED) {
    result = -4;
    rcl_reset_error();
  }
  if (rmw_serialized_message_fini(&message) != RMW_RET_OK) {
    rcl_reset_error();
    return -5;
  }
  return result;
}
