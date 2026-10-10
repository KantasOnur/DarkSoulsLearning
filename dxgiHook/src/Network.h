#pragma once

#include <winsock2.h>
#include <atomic>
#include <string>

class Network
{
public:
    bool Start();
    bool SendAndWaitForAck(const char* message);

private:
    SOCKET m_serverSocket = INVALID_SOCKET;
    std::atomic<SOCKET> m_clientSocket{ INVALID_SOCKET };
};
