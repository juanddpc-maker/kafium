-- Kafium 0009: a short note per order line, e.g. "sin canela" (written once with the line).
ALTER TABLE kafium.order_items
  ADD COLUMN note text CHECK (note IS NULL OR char_length(note) BETWEEN 1 AND 140);
