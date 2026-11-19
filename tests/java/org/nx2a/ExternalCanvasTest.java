package org.nx2a;

public final class ExternalCanvasTest {
    public static void main(String[] args) {
        int[] size = ExternalDisplay.parseCanvasSize("1920x1080");
        if (size == null || size[0] != 1920 || size[1] != 1080) throw new AssertionError();
        for (String invalid : new String[]{"", "0x1080", "1920x-1", "5000x1080", "abc", "1x2x3", null}) {
            if (ExternalDisplay.parseCanvasSize(invalid) != null) throw new AssertionError();
        }
    }
}
