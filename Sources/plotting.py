"""Graph of one bake. Only matplotlib (no Qt), so it can be tested on its own."""
import matplotlib.dates as mdates

LINE_COLOR = "#F59E0B"
TARGET_COLOR = "#1D4ED8"


def setup_axes(ax, oven_id, temp_target=None, hold_seconds=None):
    """Clear the axes and draw the empty graph. Returns the (empty) temperature line."""
    ax.clear()
    title = "Oven Temperature"
    if temp_target is not None:
        hold = f"{hold_seconds // 60} min" if hold_seconds % 60 == 0 else f"{hold_seconds} sec"
        title = f"{oven_id}    Target {temp_target} °C / {hold}"
    ax.set_title(title)
    ax.set_xlabel("Time (H:M:S)")
    ax.set_ylabel("Temperature (°C)")
    ax.grid(True)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    if temp_target is not None:
        ax.axhline(temp_target, color=TARGET_COLOR, linestyle="--", linewidth=1.5)
    (line,) = ax.plot([], [], color=LINE_COLOR, linewidth=2.5)
    ax.figure.autofmt_xdate()
    return line


def update_axes(ax, line, run, span):
    """Draw every reading of `run`. Returns the hold-time span (pass it back next time)."""
    x = mdates.date2num(run.times)
    line.set_data(x, run.temps)
    if run.triggered:
        if span is not None:
            span.remove()
        span = ax.axvspan(mdates.date2num(run.trigger_time), x[-1],
                          color=LINE_COLOR, alpha=0.2, zorder=0)
    ax.relim()
    ax.autoscale_view()
    return span
