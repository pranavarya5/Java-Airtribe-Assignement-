package com.bookmyshow.concurrency;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.locks.ReentrantLock;

/**
 * Concurrency and load tests for the BookMyShow seat-locking design:
 *  1. Pessimistic locking under 1,000-thread contention (sorted lock order)
 *  2. Optimistic locking (version CAS) under 1,000-thread contention
 *  3. Redis-style TTL seat lock + timed hold expiration & reclamation
 *  4. Idempotent payment webhook deduplication + late-webhook refund handling
 *  5. Partitioned queue burst handling for flash-sale traffic spikes
 */
public class SeatBookingLoadTest {

    enum SeatStatus { AVAILABLE, HELD, BOOKED }

    static final class ShowSeat {
        final int seatId;
        final ReentrantLock lock = new ReentrantLock();
        SeatStatus status = SeatStatus.AVAILABLE;
        Integer lockedByUserId = null;
        long lockedUntilMs = 0L;
        int version = 0;

        ShowSeat(int seatId) {
            this.seatId = seatId;
        }
    }

    static final class Booking {
        final int bookingId;
        final int userId;
        final List<Integer> seatIds;
        volatile String status = "PENDING_PAYMENT";

        Booking(int bookingId, int userId, List<Integer> seatIds) {
            this.bookingId = bookingId;
            this.userId = userId;
            this.seatIds = seatIds;
        }
    }

    /**
     * In-memory model of Redis SET key val NX PX ttlMs + Lua multi-seat atomic lock.
     */
    static final class RedisSeatLockStore {
        private static final class LockEntry {
            final int userId;
            final long expiresAtMs;

            LockEntry(int userId, long expiresAtMs) {
                this.userId = userId;
                this.expiresAtMs = expiresAtMs;
            }
        }

        private final Map<String, LockEntry> store = new ConcurrentHashMap<>();

        synchronized boolean acquireMultiSeatLock(int showId, List<Integer> seatIds, int userId, long ttlMs) {
            long now = System.currentTimeMillis();
            for (int seatId : seatIds) {
                String key = "lock:show:" + showId + ":seat:" + seatId;
                LockEntry existing = store.get(key);
                if (existing != null && existing.expiresAtMs >= now && existing.userId != userId) {
                    return false;
                }
            }
            for (int seatId : seatIds) {
                String key = "lock:show:" + showId + ":seat:" + seatId;
                store.put(key, new LockEntry(userId, now + ttlMs));
            }
            return true;
        }
    }

    static boolean tryHoldSeatsPessimistic(
            Map<Integer, ShowSeat> seatMap,
            List<Integer> requestedSeatIds,
            int userId,
            long holdTtlMs) {

        // Always lock in ascending seatId order so concurrent multi-seat bookings cannot deadlock
        List<Integer> sortedIds = new ArrayList<>(requestedSeatIds);
        Collections.sort(sortedIds);

        List<ShowSeat> locked = new ArrayList<>(sortedIds.size());
        try {
            for (int seatId : sortedIds) {
                ShowSeat seat = seatMap.get(seatId);
                seat.lock.lock();
                locked.add(seat);
            }

            long now = System.currentTimeMillis();
            for (ShowSeat seat : locked) {
                boolean canClaim = seat.status == SeatStatus.AVAILABLE
                        || (seat.status == SeatStatus.HELD && seat.lockedUntilMs < now);
                if (!canClaim) {
                    return false;
                }
            }

            for (ShowSeat seat : locked) {
                seat.status = SeatStatus.HELD;
                seat.lockedByUserId = userId;
                seat.lockedUntilMs = now + holdTtlMs;
                seat.version++;
            }
            return true;
        } finally {
            for (int i = locked.size() - 1; i >= 0; i--) {
                locked.get(i).lock.unlock();
            }
        }
    }

    static boolean tryHoldSingleSeatOptimistic(ShowSeat seat, int userId, long holdTtlMs) {
        int seenVersion;
        long now = System.currentTimeMillis();
        synchronized (seat) {
            boolean canClaim = seat.status == SeatStatus.AVAILABLE
                    || (seat.status == SeatStatus.HELD && seat.lockedUntilMs < now);
            if (!canClaim) {
                return false;
            }
            seenVersion = seat.version;
        }

        synchronized (seat) {
            now = System.currentTimeMillis();
            boolean stillClaimable = seat.status == SeatStatus.AVAILABLE
                    || (seat.status == SeatStatus.HELD && seat.lockedUntilMs < now);
            if (seat.version != seenVersion || !stillClaimable) {
                return false;
            }
            seat.status = SeatStatus.HELD;
            seat.lockedByUserId = userId;
            seat.lockedUntilMs = now + holdTtlMs;
            seat.version++;
            return true;
        }
    }

    static int releaseExpiredHolds(Map<Integer, ShowSeat> seatMap) {
        int released = 0;
        long now = System.currentTimeMillis();
        for (ShowSeat seat : seatMap.values()) {
            seat.lock.lock();
            try {
                if (seat.status == SeatStatus.HELD && seat.lockedUntilMs < now) {
                    seat.status = SeatStatus.AVAILABLE;
                    seat.lockedByUserId = null;
                    seat.lockedUntilMs = 0L;
                    seat.version++;
                    released++;
                }
            } finally {
                seat.lock.unlock();
            }
        }
        return released;
    }

    static String processPaymentWebhook(
            Set<String> processedEventLedger,
            String gatewayEventId,
            Booking booking,
            Map<Integer, ShowSeat> seatMap,
            AtomicInteger confirmations,
            AtomicInteger refundsTriggered) {

        if (!processedEventLedger.add(gatewayEventId)) {
            return "IGNORED_DUPLICATE";
        }

        synchronized (booking) {
            if (!"PENDING_PAYMENT".equals(booking.status)) {
                return "IGNORED_TERMINAL_STATE";
            }

            List<Integer> sortedIds = new ArrayList<>(booking.seatIds);
            Collections.sort(sortedIds);

            List<ShowSeat> locked = new ArrayList<>(sortedIds.size());
            try {
                for (int seatId : sortedIds) {
                    ShowSeat seat = seatMap.get(seatId);
                    seat.lock.lock();
                    locked.add(seat);
                }

                // Check that this user still owns the hold (it may have expired and been booked by someone else)
                for (ShowSeat seat : locked) {
                    if (seat.status != SeatStatus.HELD
                            || seat.lockedByUserId == null
                            || seat.lockedByUserId != booking.userId) {
                        booking.status = "FAILED_REFUND_INITIATED";
                        refundsTriggered.incrementAndGet();
                        return "LATE_WEBHOOK_REFUND";
                    }
                }

                for (ShowSeat seat : locked) {
                    seat.status = SeatStatus.BOOKED;
                    seat.lockedByUserId = null;
                    seat.lockedUntilMs = 0L;
                    seat.version++;
                }
                booking.status = "CONFIRMED";
                confirmations.incrementAndGet();
                return "PROCESSED";
            } finally {
                for (int i = locked.size() - 1; i >= 0; i--) {
                    locked.get(i).lock.unlock();
                }
            }
        }
    }

    public static void main(String[] args) throws Exception {
        System.out.println("BookMyShow Concurrency & Load Test (" + Instant.now() + ")\n");

        testPessimisticContention();
        testOptimisticContention();
        testRedisAndTimedHoldExpiry();
        testIdempotentWebhooksAndLateRefund();
        testBurstQueueHandling();

        System.out.println("\nAll concurrency, hold-expiry, webhook, and burst-queue checks passed.");
    }

    private static void testPessimisticContention() throws InterruptedException {
        int totalSeats = 10;
        int totalUsers = 1000;
        Map<Integer, ShowSeat> seatMap = new ConcurrentHashMap<>();
        for (int i = 1; i <= totalSeats; i++) {
            seatMap.put(i, new ShowSeat(i));
        }

        Map<Integer, Integer> seatOwners = new ConcurrentHashMap<>();
        AtomicInteger wins = new AtomicInteger();
        AtomicInteger losses = new AtomicInteger();

        ExecutorService pool = Executors.newFixedThreadPool(64);
        CountDownLatch gate = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(totalUsers);

        long startNs = System.nanoTime();
        for (int u = 1; u <= totalUsers; u++) {
            final int userId = u;
            final int seatId = ((u - 1) % totalSeats) + 1;
            pool.submit(() -> {
                try {
                    gate.await();
                    if (tryHoldSeatsPessimistic(seatMap, List.of(seatId), userId, 600_000L)) {
                        wins.incrementAndGet();
                        if (seatOwners.putIfAbsent(seatId, userId) != null) {
                            throw new AssertionError("Double booking detected on seat " + seatId);
                        }
                    } else {
                        losses.incrementAndGet();
                    }
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                } finally {
                    done.countDown();
                }
            });
        }

        gate.countDown();
        done.await(15, TimeUnit.SECONDS);
        pool.shutdown();
        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNs);

        if (wins.get() != totalSeats || seatOwners.size() != totalSeats) {
            throw new AssertionError("Unexpected win count: " + wins.get());
        }
        System.out.printf("1. Pessimistic locking:  %d threads -> %d holds, %d rejected, 0 double-bookings (%d ms)%n",
                totalUsers, wins.get(), losses.get(), elapsedMs);
    }

    private static void testOptimisticContention() throws InterruptedException {
        int totalSeats = 10;
        int totalUsers = 1000;
        Map<Integer, ShowSeat> seatMap = new ConcurrentHashMap<>();
        for (int i = 1; i <= totalSeats; i++) {
            seatMap.put(i, new ShowSeat(i));
        }

        AtomicInteger wins = new AtomicInteger();
        AtomicInteger conflicts = new AtomicInteger();

        ExecutorService pool = Executors.newFixedThreadPool(64);
        CountDownLatch gate = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(totalUsers);

        long startNs = System.nanoTime();
        for (int u = 1; u <= totalUsers; u++) {
            final int userId = u;
            final int seatId = ((u - 1) % totalSeats) + 1;
            pool.submit(() -> {
                try {
                    gate.await();
                    if (tryHoldSingleSeatOptimistic(seatMap.get(seatId), userId, 600_000L)) {
                        wins.incrementAndGet();
                    } else {
                        conflicts.incrementAndGet();
                    }
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                } finally {
                    done.countDown();
                }
            });
        }

        gate.countDown();
        done.await(15, TimeUnit.SECONDS);
        pool.shutdown();
        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNs);

        if (wins.get() != totalSeats) {
            throw new AssertionError("Unexpected optimistic win count: " + wins.get());
        }
        System.out.printf("2. Optimistic CAS:       %d threads -> %d holds, %d conflicts, 0 double-bookings (%d ms)%n",
                totalUsers, wins.get(), conflicts.get(), elapsedMs);
    }

    private static void testRedisAndTimedHoldExpiry() throws InterruptedException {
        RedisSeatLockStore redis = new RedisSeatLockStore();
        Map<Integer, ShowSeat> seatMap = new ConcurrentHashMap<>();
        seatMap.put(1, new ShowSeat(1));
        seatMap.put(2, new ShowSeat(2));

        // User 101 acquires Redis fast-path lock + DB hold with 150ms TTL
        boolean redisOk = redis.acquireMultiSeatLock(1, List.of(1, 2), 101, 150L);
        boolean dbOk = tryHoldSeatsPessimistic(seatMap, List.of(1, 2), 101, 150L);
        boolean user102BlockedRedis = redis.acquireMultiSeatLock(1, List.of(1, 2), 102, 600_000L);

        if (!redisOk || !dbOk || user102BlockedRedis) {
            throw new AssertionError("Redis + DB hold check failed");
        }

        Thread.sleep(220L);
        int released = releaseExpiredHolds(seatMap);
        boolean user102Redis = redis.acquireMultiSeatLock(1, List.of(1, 2), 102, 600_000L);
        boolean user102Db = tryHoldSeatsPessimistic(seatMap, List.of(1, 2), 102, 600_000L);

        if (released != 2 || !user102Redis || !user102Db) {
            throw new AssertionError("Expired hold was not reclaimed");
        }
        System.out.printf("3. Redis + Hold Expiry:  Released %d expired holds after TTL -> reclaimed cleanly (0 lost holds)%n",
                released);
    }

    private static void testIdempotentWebhooksAndLateRefund() throws InterruptedException {
        int retries = 200;
        Map<Integer, ShowSeat> seatMap = new ConcurrentHashMap<>();
        seatMap.put(1, new ShowSeat(1));
        seatMap.put(2, new ShowSeat(2));

        tryHoldSeatsPessimistic(seatMap, List.of(1, 2), 501, 600_000L);
        Booking booking = new Booking(9001, 501, List.of(1, 2));

        Set<String> ledger = ConcurrentHashMap.newKeySet();
        AtomicInteger confirmations = new AtomicInteger();
        AtomicInteger refunds = new AtomicInteger();
        AtomicInteger duplicates = new AtomicInteger();

        ExecutorService pool = Executors.newFixedThreadPool(32);
        CountDownLatch gate = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(retries);

        for (int i = 0; i < retries; i++) {
            pool.submit(() -> {
                try {
                    gate.await();
                    String res = processPaymentWebhook(
                            ledger, "evt_rzp_duplicate_001", booking, seatMap, confirmations, refunds);
                    if ("IGNORED_DUPLICATE".equals(res)) {
                        duplicates.incrementAndGet();
                    }
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                } finally {
                    done.countDown();
                }
            });
        }

        gate.countDown();
        done.await(10, TimeUnit.SECONDS);
        pool.shutdown();

        if (confirmations.get() != 1 || duplicates.get() != retries - 1 || !"CONFIRMED".equals(booking.status)) {
            throw new AssertionError("Webhook deduplication failed");
        }

        // Edge case: late webhook arrives after hold expired and another user took seat 3
        seatMap.put(3, new ShowSeat(3));
        tryHoldSeatsPessimistic(seatMap, List.of(3), 777, 600_000L); // User 777 now holds seat 3
        Booking staleBooking = new Booking(9002, 502, List.of(3));
        String lateRes = processPaymentWebhook(
                ledger, "evt_rzp_late_002", staleBooking, seatMap, confirmations, refunds);

        if (!"LATE_WEBHOOK_REFUND".equals(lateRes) || refunds.get() != 1) {
            throw new AssertionError("Late webhook refund guard failed");
        }

        System.out.printf("4. Idempotent Webhook:   %d retries -> %d confirmed, %d duplicates ignored; late webhook -> %d refund%n",
                retries, confirmations.get(), duplicates.get(), refunds.get());
    }

    private static void testBurstQueueHandling() throws Exception {
        int numShows = 4;
        int seatsPerShow = 25;
        int burstRequests = 2000;

        List<Map<Integer, ShowSeat>> showInventories = new ArrayList<>();
        List<BlockingQueue<Runnable>> partitionedQueues = new ArrayList<>();
        ExecutorService workers = Executors.newFixedThreadPool(numShows);

        for (int s = 0; s < numShows; s++) {
            Map<Integer, ShowSeat> seats = new ConcurrentHashMap<>();
            for (int id = 1; id <= seatsPerShow; id++) {
                seats.put(id, new ShowSeat(id));
            }
            showInventories.add(seats);

            BlockingQueue<Runnable> queue = new ArrayBlockingQueue<>(1000);
            partitionedQueues.add(queue);

            // Single partition consumer per show shard keeps DB connection usage bounded
            workers.submit(() -> {
                while (!Thread.currentThread().isInterrupted()) {
                    try {
                        Runnable task = queue.take();
                        task.run();
                    } catch (InterruptedException e) {
                        Thread.currentThread().interrupt();
                        break;
                    }
                }
            });
        }

        AtomicInteger booked = new AtomicInteger();
        AtomicInteger rejected = new AtomicInteger();
        List<CompletableFuture<Void>> futures = new ArrayList<>(burstRequests);

        long startNs = System.nanoTime();
        for (int r = 0; r < burstRequests; r++) {
            final int showIdx = r % numShows;
            final int seatId = (r / numShows) % seatsPerShow + 1;
            final int userId = 1000 + r;

            CompletableFuture<Void> cf = new CompletableFuture<>();
            futures.add(cf);

            partitionedQueues.get(showIdx).put(() -> {
                try {
                    boolean ok = tryHoldSeatsPessimistic(
                            showInventories.get(showIdx), List.of(seatId), userId, 600_000L);
                    if (ok) {
                        booked.incrementAndGet();
                    } else {
                        rejected.incrementAndGet();
                    }
                    cf.complete(null);
                } catch (Throwable t) {
                    cf.completeExceptionally(t);
                }
            });
        }

        CompletableFuture.allOf(futures.toArray(new CompletableFuture[0])).get(15, TimeUnit.SECONDS);
        workers.shutdownNow();
        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNs);

        int expectedTotal = numShows * seatsPerShow;
        if (booked.get() != expectedTotal || booked.get() + rejected.get() != burstRequests) {
            throw new AssertionError("Burst queue totals mismatch");
        }

        System.out.printf("5. Burst Queue Handling: %d burst requests across %d show partitions -> %d booked, %d sold-out (%d ms)%n",
                burstRequests, numShows, booked.get(), rejected.get(), elapsedMs);
    }
}
