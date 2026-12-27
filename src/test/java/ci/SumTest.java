package ci;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class SumTest {
    @Test
    void addsTwoNumbers() {
        assertEquals(3, Sum.add(1, 2));
    }
}
