// SPDX-License-Identifier: MIT
#pragma once

#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fcntl.h>
#include <fstream>
#include <functional>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <unistd.h>

namespace harmony_admission {
inline bool inference_path(const std::string & path) {
    return path == "/completion" || path == "/completions" || path == "/v1/completions" ||
        path == "/chat/completions" || path == "/v1/chat/completions" || path == "/v1/responses" || path == "/responses" || path == "/v1/messages" ||
        path == "/v1/audio/transcriptions" || path == "/audio/transcriptions" ||
        path == "/embedding" || path == "/embeddings" || path == "/v1/embeddings" ||
        path == "/reranking" || path == "/rerank" || path == "/v1/rerank" || path == "/v1/reranking" || path == "/infill";
}
inline bool foreground() {
    std::ifstream file("/proc/self/cgroup");
    std::string line;
    while (std::getline(file, line)) {
        const auto colon = line.find(':');
        if (colon != std::string::npos && (line.substr(colon) == ":cpuset:/foreground-app" || line.substr(colon) == ":cpuset:/top-app")) return true;
    }
    return false;
}
class lease {
    std::string base;
public:
    lease() = default;
    lease(const lease &) = delete;
    lease & operator=(const lease &) = delete;
    ~lease() {
        if (!base.empty()) {
            unlink((base + ".req").c_str());
            unlink((base + ".ack").c_str());
            unlink((base + ".tmp").c_str());
        }
    }
    static std::shared_ptr<lease> acquire(const std::string & path, const std::function<bool()> & cancelled,
            const std::string & directory = std::getenv("HARMONY_INFERENCE_ADMISSION_DIR") ? std::getenv("HARMONY_INFERENCE_ADMISSION_DIR") : "",
            const std::function<bool()> & placement = foreground, int timeout_ms = 5000) {
        if (directory.empty() || !inference_path(path)) return nullptr;
        if (directory.front() != '/') throw std::runtime_error("Invalid HAP admission directory");
        auto result = std::make_shared<lease>();
        unsigned char bytes[16];
        const int random = open("/dev/urandom", O_RDONLY | O_CLOEXEC);
        if (random < 0) throw std::runtime_error("Cannot create inference identity");
        size_t offset = 0;
        while (offset < sizeof(bytes)) {
            const auto count = read(random, bytes + offset, sizeof(bytes) - offset);
            if (count < 0 && errno == EINTR) continue;
            if (count <= 0) { close(random); throw std::runtime_error("Cannot create inference identity"); }
            offset += static_cast<size_t>(count);
        }
        close(random);
        std::string nonce;
        for (auto byte : bytes) { nonce += "0123456789abcdef"[byte >> 4]; nonce += "0123456789abcdef"[byte & 15]; }
        result->base = directory + "/" + nonce;
        std::ifstream stat("/proc/self/stat");
        std::string text, ticks, token;
        std::getline(stat, text);
        const auto end = text.rfind(')');
        if (end == std::string::npos) throw std::runtime_error("Invalid inference process identity");
        std::istringstream fields(text.substr(end + 1));
        for (int field = 0; field < 20; ++field) {
            if (!(fields >> token)) throw std::runtime_error("Invalid inference process identity");
            ticks = token;
        }
        const std::string identity = std::to_string(getpid()) + " " + ticks + "\n";
        const int file = open((result->base + ".tmp").c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
        if (file < 0) throw std::runtime_error("Cannot publish inference request");
        const auto count = write(file, identity.data(), identity.size());
        const int closed = close(file);
        if (count != static_cast<ssize_t>(identity.size()) || closed != 0 || rename((result->base + ".tmp").c_str(), (result->base + ".req").c_str()) != 0) {
            throw std::runtime_error("Cannot publish inference request");
        }
        const auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
        bool granted = false;
        do {
            if (cancelled()) throw std::runtime_error("Inference cancelled before admission");
            if (!granted) {
                const int ack = open((result->base + ".ack").c_str(), O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
                if (ack >= 0) {
                    char buffer[8]{};
                    const auto size = read(ack, buffer, sizeof(buffer)); close(ack);
                    if (size != 3 || std::string(buffer, 3) != "ok\n") throw std::runtime_error("HAP denied foreground inference");
                    granted = true;
                } else if (errno != ENOENT) throw std::runtime_error("Cannot read HAP inference admission");
            }
            if (granted && placement()) return result;
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        } while (std::chrono::steady_clock::now() < until);
        throw std::runtime_error("HAP inference admission timed out");
    }
};
} // namespace harmony_admission
