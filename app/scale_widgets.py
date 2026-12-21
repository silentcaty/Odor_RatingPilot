"""Shared empty / hovered / selected dots matching the source experiment."""
from rating_state import nearest_value


class DiscreteScale:
    def __init__(self, ui, options, y, x_start=-.45, x_end=.59, radius=.014,
                 number_dy=-.055, anchor_dy=.055, label_height=.022):
        self.ui, self.options, self.y = ui, options, y
        self.x_start, self.x_end = x_start, x_end
        self.xs = [x_start+i*(x_end-x_start)/(len(options)-1) for i in range(len(options))]
        self.anchor_dy = anchor_dy
        self.track = ui.visual.Line(ui.win, start=(x_start, y), end=(x_end, y),
                                    lineColor="#9A9A9A", lineWidth=2, autoLog=False)
        self.dots = [ui.visual.Circle(ui.win, radius=radius, pos=(x, y), edges=64,
                                      fillColor="#5E5E5E", lineColor="#DCDCDC", lineWidth=3,
                                      autoLog=False) for x in self.xs]
        self.halos = [ui.visual.Circle(ui.win, radius=radius*1.64, pos=(x, y), edges=64,
                                       fillColor="#808080", lineColor="#808080", lineWidth=0,
                                       autoLog=False) for x in self.xs]
        self.numbers = [ui.text(str(i+1), (x, y+number_dy), label_height, "#DCDCDC")
                        for i, x in enumerate(self.xs)]
        self.anchor_indices = (0, len(options)//2, len(options)-1)
        # Reserve a separate text cell above every tick. Allow a margin for
        # full-width Chinese characters without moving the three fixed labels.
        step = abs(self.xs[1] - self.xs[0])
        size = min(label_height, .80 * step / max(1, max(map(len, options))))
        wrap = .95 * step
        self.anchors = {i: ui.text(options[i], (self.xs[i], y+anchor_dy), size,
                                   "#DCDCDC", wrap=wrap) for i in self.anchor_indices}
        self.selected_label = ui.text("", (0, y+anchor_dy), size, wrap=wrap)
        self._style = None

    def value_at(self, pos):
        return nearest_value(*pos, self.y, self.x_start, self.x_end, len(self.options))

    def stimuli(self, selected=None, hovered=None):
        index = selected-1 if selected is not None else None
        extra_label = index is not None and index not in self.anchors
        if (selected, hovered) != self._style:
            for value, (dot, number) in enumerate(zip(self.dots, self.numbers), 1):
                dot.fillColor = "white" if value == selected else "#5E5E5E"
                dot.lineColor = "white" if value in (selected, hovered) else "#DCDCDC"
                dot.lineWidth = 5 if value == hovered and value != selected else 3
                number.color = "white" if value in (selected, hovered) else "#DCDCDC"
            if self._style is None or selected != self._style[0]:
                for i, anchor in self.anchors.items():
                    anchor.color = "white" if i == index else "#DCDCDC"
                if extra_label:
                    self.selected_label.text = self.options[index]
                    self.selected_label.pos = (self.xs[index], self.y+self.anchor_dy)
            self._style = (selected, hovered)
        stims = [self.track, *self.anchors.values()]
        if extra_label:
            stims.append(self.selected_label)
        if index is not None:
            stims.append(self.halos[index])
        stims.extend(self.dots)
        stims.extend(self.numbers)
        return stims
