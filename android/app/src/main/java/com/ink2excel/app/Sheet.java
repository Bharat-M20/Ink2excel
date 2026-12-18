package com.ink2excel.app;

import java.util.ArrayList;
import java.util.List;

/** Coordinates refer to the deskewed source shown in the review screen. */
final class Sheet {
    static final int MAX_CELLS = 600;
    static final class Cell {
        String text = "";
        boolean review;
        int x, y, width, height;
    }

    final List<List<Cell>> rows = new ArrayList<>();
    int columns;

    Sheet(int rowCount, int columns) {
        if (rowCount < 1 || columns < 1 || rowCount > MAX_CELLS / columns)
            throw new IllegalArgumentException("Crop to one table or a smaller section and try again.");
        this.columns = columns;
        for (int i = 0; i < rowCount; i++) addRow();
    }

    void addRow() {
        List<Cell> row = new ArrayList<>();
        for (int i = 0; i < columns; i++) row.add(new Cell());
        rows.add(row);
    }

    void addColumn() {
        for (List<Cell> row : rows) row.add(new Cell());
        columns++;
    }
}
