#pragma once
#include <cstdint>
#include <functional>
#include <memory>
#include <ostream>
#include <string>
#include <utility>
#include "../../mavsdk.hpp"

// Mirrors the public API of MAVSDK v4.4 MavlinkDirect (plugins/mavlink_direct/mavlink_direct.hpp).
namespace mavsdk {
class MavlinkDirect {
public:
    explicit MavlinkDirect(std::shared_ptr<System>) {}
    struct MavlinkMessage {
        std::string message_name{};
        uint32_t system_id{};
        uint32_t component_id{};
        uint32_t target_system_id{};
        uint32_t target_component_id{};
        std::string fields_json{};
    };
    enum class Result { Unknown, Success, Error, InvalidMessage, InvalidField, ConnectionError, NoSystem, Timeout };
    using MessageCallback = std::function<void(MavlinkMessage)>;
    using MessageHandle = Handle<MavlinkMessage>;
    Result send_message(MavlinkMessage) const { return Result::Success; }
    MessageHandle subscribe_message(std::string, const MessageCallback&) { return {}; }
    void unsubscribe_message(MessageHandle) {}
    Result load_custom_xml(std::string) const { return Result::Success; }
    using SendCommandCallback = std::function<void(Result, MavlinkMessage)>;
    void send_command_async(MavlinkMessage, const SendCommandCallback) {}
    std::pair<Result, MavlinkMessage> send_command(MavlinkMessage) const { return {Result::Success, {}}; }
};
inline std::ostream& operator<<(std::ostream& s, MavlinkDirect::Result) { return s; }
} // namespace mavsdk
