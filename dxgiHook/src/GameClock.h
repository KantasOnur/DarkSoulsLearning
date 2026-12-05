#pragma once

// Runs the game's clock faster than real time without changing what one frame is.
//
// The game paces itself with QueryPerformanceCounter (plus the C++ runtime's
// clocks and Sleep): it waits until 1/60 s has passed, then simulates 1/60 s.
// Scaling every clock it reads by `speed` makes those waits `speed` times
// shorter, so frames come faster while each frame still advances the game by
// the same 1/60 s and frame-counted logic (animation frames, grace windows)
// stays valid. Speed 1 is the real clock.
namespace GameClock
{
    // Patch the game executable's imports of the clock and sleep functions.
    void Install();
    // Change the speed (1 = real time); the clocks stay continuous.
    void SetSpeed(unsigned speed);
    unsigned Speed();
}
