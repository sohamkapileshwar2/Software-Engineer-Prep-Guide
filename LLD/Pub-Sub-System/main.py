import logging
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from pub_sub_system import PubSubSystem
from publisher import Publisher
from subscriber import SubscriberInterface


if __name__ == "__main__":

    # ======================================================================
    # SETUP
    # ======================================================================
    logging.basicConfig(level=logging.INFO, format="%(threadName)s %(levelname)s %(message)s")
    print("=" * 60)
    print("Starting Pub Sub System")
    print("=" * 60)

    system = PubSubSystem(workers=5)
    publisher = Publisher(system)
    print("System and publisher created")

    # Test subscribers are Mocks (no custom classes needed).
    # Setting side_effect = some_list.append makes the mock record every
    # message it receives into that list. list.append is thread-safe in CPython.

    # ======================================================================
    # TEST 1: Basic delivery
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 1] Basic delivery: 1 publisher -> 1 subscriber")
    print("-" * 60)

    system.addTopic("news")
    print("Topic 'news' added")

    sub1_inbox = []
    sub1 = Mock(spec=SubscriberInterface)
    sub1.onMessage.side_effect = sub1_inbox.append
    system.addSubscriber("news", sub1)
    print("sub1 subscribed to 'news'")

    publisher.publish("news", "hello", {"id": 1})
    print("Published message id=1")

    # drain: wait for in-flight deliveries, then give dispatcher a fresh pool
    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    assert [m.payload["id"] for m in sub1_inbox] == [1], sub1_inbox
    print("PASS: sub1 received id=1")

    # ======================================================================
    # TEST 2: Fan-out
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 2] Fan-out: 1 message -> 3 more subscribers")
    print("-" * 60)

    fanout_inboxes = [[], [], []]
    fanout_subs = []
    for inbox in fanout_inboxes:
        sub = Mock(spec=SubscriberInterface)
        sub.onMessage.side_effect = inbox.append
        system.addSubscriber("news", sub)
        fanout_subs.append(sub)
    print("3 more subscribers added to 'news' (4 total)")

    publisher.publish("news", "fanout", {"id": 2})
    print("Published message id=2")

    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    for inbox in fanout_inboxes:
        assert [m.payload["id"] for m in inbox] == [2], inbox
    assert [m.payload["id"] for m in sub1_inbox] == [1, 2], sub1_inbox
    print("PASS: all 4 subscribers received id=2")

    # ======================================================================
    # TEST 3: Topic isolation
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 3] Topic isolation: message on 'sports' must not reach 'news'")
    print("-" * 60)

    system.addTopic("sports")
    sports_inbox = []
    sports_sub = Mock(spec=SubscriberInterface)
    sports_sub.onMessage.side_effect = sports_inbox.append
    system.addSubscriber("sports", sports_sub)
    print("sports_sub subscribed to 'sports'")

    publisher.publish("sports", "goal", {"id": 3})
    print("Published message id=3 on 'sports'")

    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    assert [m.payload["id"] for m in sports_inbox] == [3], sports_inbox
    assert 3 not in [m.payload["id"] for m in sub1_inbox]
    print("PASS: sports message stayed in 'sports'")

    # ======================================================================
    # TEST 4: Failing subscriber does not affect others
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 4] Failure isolation (one ERROR log with traceback expected)")
    print("-" * 60)

    system.addTopic("alerts")

    bad_sub = Mock(spec=SubscriberInterface)
    bad_sub.onMessage.side_effect = RuntimeError("boom from bad_sub")

    good_inbox = []
    good_sub = Mock(spec=SubscriberInterface)
    good_sub.onMessage.side_effect = good_inbox.append

    system.addSubscriber("alerts", bad_sub)
    system.addSubscriber("alerts", good_sub)
    print("bad_sub (always raises) and good_sub subscribed to 'alerts'")

    publisher.publish("alerts", "fire", {"id": 4})
    print("Published message id=4")

    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    assert [m.payload["id"] for m in good_inbox] == [4], good_inbox
    assert bad_sub.onMessage.call_count == 1
    print("PASS: good_sub still received id=4, bad_sub error was logged not propagated")

    # ======================================================================
    # TEST 5: Remove subscriber
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 5] removeSubscriber stops further delivery")
    print("-" * 60)

    system.removeSubscriber("news", fanout_subs[0])
    print("fanout_subs[0] removed from 'news'")

    publisher.publish("news", "after-remove", {"id": 5})
    print("Published message id=5")

    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    assert [m.payload["id"] for m in fanout_inboxes[0]] == [2], fanout_inboxes[0]
    assert [m.payload["id"] for m in fanout_inboxes[1]] == [2, 5], fanout_inboxes[1]
    print("PASS: removed subscriber got nothing new, others got id=5")

    # ======================================================================
    # TEST 6: Edge cases
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 6] Edge cases")
    print("-" * 60)

    # 6a: removing a subscriber that is not subscribed
    system.removeSubscriber("news", fanout_subs[0])
    print("PASS (6a): removing an absent subscriber is a no-op")

    # 6b: subscribing the same subscriber twice
    system.addSubscriber("news", fanout_subs[1])
    publisher.publish("news", "dup-check", {"id": 6})
    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)
    assert [m.payload["id"] for m in fanout_inboxes[1]] == [2, 5, 6], fanout_inboxes[1]
    print("PASS (6b): duplicate subscribe did not cause double delivery")

    # 6c: publishing to a topic that does not exist
    try:
        publisher.publish("ghost", "x", {"id": 0})
        print("FAIL (6c): expected ValueError")
    except ValueError as e:
        print("PASS (6c): unknown topic raises ValueError ->", e)

    # 6d: re-adding an existing topic must keep its subscribers
    system.addTopic("news")
    assert len(system.topics["news"].subscribers) == 3, system.topics["news"].subscribers
    print("PASS (6d): re-adding existing topic kept its subscribers")

    # ======================================================================
    # TEST 7: Concurrent publishers
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 7] Concurrency: 10 publisher threads, 1000 messages, 1 subscriber")
    print("-" * 60)

    system.addTopic("load")
    load_inbox = []
    load_sub = Mock(spec=SubscriberInterface)
    load_sub.onMessage.side_effect = load_inbox.append
    system.addSubscriber("load", load_sub)
    print("load_sub subscribed to 'load'")

    with ThreadPoolExecutor(max_workers=10) as publisher_threads:
        for i in range(1000):
            publisher_threads.submit(publisher.publish, "load", "m", {"id": i})
    print("All 1000 publishes submitted and returned")

    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    received_ids = sorted(m.payload["id"] for m in load_inbox)
    assert len(received_ids) == 1000, len(received_ids)
    assert received_ids == list(range(1000))
    print("PASS: 1000/1000 delivered, none lost, none duplicated")

    # ======================================================================
    # TEST 8: Subscribe/unsubscribe while publishing
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 8] Concurrency: 50 removals racing with 500 publishes")
    print("-" * 60)

    system.addTopic("churn")
    churn_subs = []
    for _ in range(50):
        sub = Mock(spec=SubscriberInterface)
        system.addSubscriber("churn", sub)
        churn_subs.append(sub)
    print("50 subscribers added to 'churn'")

    churn_futures = []
    with ThreadPoolExecutor(max_workers=10) as churn_threads:
        for i in range(500):
            churn_futures.append(churn_threads.submit(publisher.publish, "churn", "m", {"id": i}))
        for sub in churn_subs:
            churn_futures.append(churn_threads.submit(system.removeSubscriber, "churn", sub))
    print("Publishes and removals finished")

    for f in churn_futures:
        f.result()  # re-raises if any call crashed
    print("No call raised an exception")

    system.dispatcher.threadPool.shutdown(wait=True)
    system.dispatcher.threadPool = ThreadPoolExecutor(max_workers=5)

    assert system.topics["churn"].subscribers == []
    print("PASS: no crashes, final subscriber list is empty")

    # ======================================================================
    # TEST 9: Remove topic
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Test 9] removeTopic")
    print("-" * 60)

    system.removeTopic("alerts")
    print("Topic 'alerts' removed")

    try:
        publisher.publish("alerts", "x", {"id": 0})
        print("FAIL: expected ValueError")
    except ValueError:
        print("PASS: publishing to a removed topic raises ValueError")

    # ======================================================================
    # SHUTDOWN
    # ======================================================================
    print("\n" + "-" * 60)
    print("[Shutdown] Publishing after shutdown must fail")
    print("-" * 60)

    system.shutdown()
    print("System shut down")

    try:
        publisher.publish("news", "late", {"id": 99})
        print("FAIL: expected RuntimeError")
    except RuntimeError as e:
        print("PASS: publish after shutdown raises RuntimeError ->", e)

    print("\n" + "=" * 60)
    print("ALL TESTS DONE")
    print("=" * 60)
