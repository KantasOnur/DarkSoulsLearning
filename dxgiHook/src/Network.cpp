#include "pch.h"
#include "Network.h"
#include "Log.h"

bool Network::Start()
{
    WSADATA wsaData{};
    const int startupResult = WSAStartup(MAKEWORD(2, 2), &wsaData);
    if (startupResult != 0)
    {
        LOG("WSAStartup failed: %d", startupResult);
        return false;
    }

    m_serverSocket = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (m_serverSocket == INVALID_SOCKET)
    {
        LOG("socket failed: %d", WSAGetLastError());
        WSACleanup();
        return false;
    }

    sockaddr_in serverAddress{};
    serverAddress.sin_family = AF_INET;
    serverAddress.sin_port = htons(8080);
    serverAddress.sin_addr.s_addr = htonl(INADDR_LOOPBACK);

    if (bind(m_serverSocket, reinterpret_cast<const sockaddr*>(&serverAddress), sizeof(serverAddress)) == SOCKET_ERROR)
    {
        LOG("bind failed: %d", WSAGetLastError());
        closesocket(m_serverSocket);
        m_serverSocket = INVALID_SOCKET;
        WSACleanup();
        return false;
    }

    if (listen(m_serverSocket, 1) == SOCKET_ERROR)
    {
        LOG("listen failed: %d", WSAGetLastError());
        closesocket(m_serverSocket);
        m_serverSocket = INVALID_SOCKET;
        WSACleanup();
        return false;
    }

    LOG("Network server listening on 127.0.0.1:8080");
    return true;
}

void Network::AcceptLoop()
{
    // Serve one client at a time; after it disconnects, wait for the next one so
    // Python scripts can be restarted without restarting the game.
    for (;;)
    {
        LOG("Waiting for Python client");
        const SOCKET client = accept(m_serverSocket, nullptr, nullptr);
        if (client == INVALID_SOCKET)
        {
            LOG("accept failed: %d", WSAGetLastError());
            Sleep(1000);
            continue;
        }

        LOG("Python client connected");
        m_clientSocket.store(client, std::memory_order_release);
        while (IsConnected())
        {
            Sleep(100);
        }
    }
}

bool Network::SendAndWaitForAck(unsigned char s_byte, char& r_byte)
{
    const SOCKET client = m_clientSocket.load(std::memory_order_acquire);
    if (client == INVALID_SOCKET)
    {
        return false;
    }

    const int sent = send(client, reinterpret_cast<const char*>(&s_byte), 1, 0);
    if (sent != 1)
    {
        LOG("send failed: %d", WSAGetLastError());
        m_clientSocket.store(INVALID_SOCKET, std::memory_order_release);
        closesocket(client);
        return false;
    }

    const int received = recv(client, &r_byte, 1, 0);
    if (received == SOCKET_ERROR)
    {
        LOG("recv failed: %d", WSAGetLastError());
        m_clientSocket.store(INVALID_SOCKET, std::memory_order_release);
        closesocket(client);
        return false;
    }
    if (received == 0)
    {
        LOG("Client disconnected");
        m_clientSocket.store(INVALID_SOCKET, std::memory_order_release);
        closesocket(client);
        return false;
    }

    return true;
}
