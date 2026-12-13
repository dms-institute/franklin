// SVA: objective judge properties.
//
// Bound to `objective_judge` by `franklin_sva_bind.sv`. Previously unbound and
// uncompiled — and wrong: the original property related the *combinational*
// `passed_comb` to the *registered* `check_*` outputs in the same cycle with
// `|->`. Those registers only update on `sample`, so at the moment the
// antecedent held they still carried the previous episode's values (or zero
// out of reset). It compared two different instants and would have fired the
// first time it ran. It never ran.

module objective_sva (
    input logic clk,
    input logic rst_n,
    input logic judge_go,      // bound to the judge's `sample` strobe
    input logic passed_comb,
    input logic passed,
    input logic check_inside,
    input logic check_rest,
    input logic check_released
);

  // The registered verdict is exactly the conjunction of the three registered
  // checks — at every instant, because they are written together. This is the
  // "no hardcoded success" invariant in hardware form: a pass cannot exist
  // without all three reasons for it.
  property p_pass_is_the_conjunction;
    @(posedge clk) disable iff (!rst_n)
      passed == (check_inside && check_rest && check_released);
  endproperty
  a_pass_is_the_conjunction: assert property (p_pass_is_the_conjunction)
    else $error("judge: passed=%0b but checks are inside=%0b rest=%0b released=%0b",
                passed, check_inside, check_rest, check_released);

  // A sample latches what the combinational logic said at that instant.
  property p_sample_latches_comb;
    @(posedge clk) disable iff (!rst_n)
      judge_go |=> (passed == $past(passed_comb));
  endproperty
  a_sample_latches_comb: assert property (p_sample_latches_comb)
    else $error("judge: sampled passed=%0b but passed_comb was %0b",
                passed, $past(passed_comb));

  // Nothing but a sample may change the verdict. A judge whose output drifts
  // between samples is not judging the observation it was given.
  property p_holds_between_samples;
    @(posedge clk) disable iff (!rst_n)
      !judge_go |=> $stable(passed);
  endproperty
  a_holds_between_samples: assert property (p_holds_between_samples);

endmodule
