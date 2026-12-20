"""Bounded proportional feedback for new position sizes."""


def drawdown_scale(equity, peak, full_drawdown, minimum):
    if peak <= 0:
        return minimum
    drawdown = max(0.0, 1 - equity / peak)
    return max(minimum, 1 - drawdown / full_drawdown)
