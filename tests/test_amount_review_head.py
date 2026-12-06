"""Codex regression checks for the applicant's submitted module and hold boundary."""
import unittest

import torch

from amount_review_dev.model import AmountReviewHead
from amount_review_dev.run import Page, decision_scores


class AmountReviewTest(unittest.TestCase):
    def test_zero_initialization_preserves_scores_and_candidate_axis(self):
        head = AmountReviewHead(3)
        for count in (0, 1, 11):
            with self.subTest(count=count):
                scores = torch.arange(count, dtype=torch.float32)
                result = head(torch.ones(count, 3), scores)
                self.assertEqual(result.shape, (count,))
                torch.testing.assert_close(result, scores)

    def test_incompatible_shapes_rejected_before_broadcast(self):
        head = AmountReviewHead(3)
        for x, scores in [(torch.ones(2, 4), torch.ones(2)), (torch.ones(2, 3), torch.ones(2, 1))]:
            with self.subTest(shape=scores.shape), self.assertRaises(ValueError):
                head(x, scores)

    def test_one_optimizer_step_can_change_hold_decision(self):
        head = AmountReviewHead(2)
        page = Page(torch.tensor([[1., 2.]]), torch.tensor([6.]), [], [])
        scores = decision_scores(page, head, 6)
        self.assertEqual(int(scores.argmax()), 0)
        loss = -scores.log_softmax(dim=0)[1]
        loss.backward()
        torch.testing.assert_close(head.correction.weight.grad, torch.tensor([[-0.5, -1.]]))
        torch.testing.assert_close(head.correction.bias.grad, torch.tensor([-0.5]))
        torch.optim.SGD(head.parameters(), lr=.1).step()
        self.assertEqual(int(decision_scores(page, head, 6).argmax()), 1)
