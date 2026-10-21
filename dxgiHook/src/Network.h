#pragma once

#include <winsock2.h>
#include <atomic>

class Network
{
public:
    bool Start();
    bool SendAndWaitForAck();

private:
    SOCKET m_serverSocket = INVALID_SOCKET;
    std::atomic<SOCKET> m_clientSocket{ INVALID_SOCKET };
};
