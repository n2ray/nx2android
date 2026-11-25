package org.nx2a;

public final class ExternalCanvasTest {
    public static void main(String[] args) {
        int[] size = ExternalDisplay.parseCanvasSize("1920x1080");
        if (size == null || size[0] != 1920 || size[1] != 1080) throw new AssertionError();
        int[] wide = ExternalDisplay.canvasForDisplay("1920x1080", 2560, 1600);
        if (wide == null || wide[0] != 1728 || wide[1] != 1080) throw new AssertionError();
        if (ExternalDisplay.canvasForDisplay("auto", 1920, 1080) != null) throw new AssertionError();
        int[] large = ExternalDisplay.canvasForDisplay("3840x2160", 5120, 1440);
        if (large == null || large[0] != 4096 || large[1] != 1152) throw new AssertionError();
        for (String invalid : new String[]{"", "0x1080", "1920x-1", "5000x1080", "abc", "1x2x3", null}) {
            if (ExternalDisplay.parseCanvasSize(invalid) != null) throw new AssertionError();
        }
    }
}
