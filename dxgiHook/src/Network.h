#pragma once

#include <winsock2.h>
#include <atomic>

class Network
{
public:
    bool Start();
    void AcceptLoop();
    bool SendAndWaitForAck(unsigned char s_byte, char& r_byte);
    bool IsConnected() const { return m_clientSocket.load(std::memory_order_acquire) != INVALID_SOCKET; }

private:
    SOCKET m_serverSocket = INVALID_SOCKET;
    std::atomic<SOCKET> m_clientSocket{ INVALID_SOCKET };
};
