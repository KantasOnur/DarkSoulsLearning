#pragma once
class Log
{
private:
	Log() = default;
public:
	~Log() = default;
	static void init();
	static void destroy();

	static void log(const char* format, ...);
};

#define LOG(format, ...) Log::log(format, ##__VA_ARGS__)
