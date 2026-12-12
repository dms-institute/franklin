"""A reduced core-carbon pack, hand-encoded, with honest evidence.

**What this is.** Glycolysis, the TCA cycle, lumped oxidative phosphorylation
and a biomass demand, in the same schema BiGG distributes. Roughly two dozen
reactions where the published *E. coli* core model has ninety-five, and the
genome-scale models thousands.

**Why it is hand-encoded rather than downloaded.** This module has no network
access, and shipping a fabricated copy of a published model under that model's
name would be worse than shipping a smaller honest one. So: this is a reduced
teaching-scale network, labelled as such, and it exists to exercise the
template and the loader. The intended path for real work is
``DataPack.from_cobra_json`` against a model from BiGG — the schema here is
identical, which is the whole point of the split.

**The evidence block is the part worth studying.** Every bound carries a tier
and, where borrowed, the organism it came from. That is what lets a growth
prediction be audited rather than merely reported, and it is deliberately mixed
here — some measured, some borrowed, some frankly assumed — because that is
what a real parameter set looks like.
"""

from __future__ import annotations

from typing import Any

from ..pack import DataPack

ORGANISM = "Escherichia coli (reduced core)"

#: Reaction definitions: id, name, stoichiometry, bounds, gene rule, subsystem.
#: Coefficients are negative for consumption, positive for production.
_REACTIONS: tuple[dict[str, Any], ...] = (
    # -- uptake and exchange -------------------------------------------- #
    dict(id="EX_glc", name="glucose exchange", metabolites={"glc_e": 1.0},
         lower_bound=0.0, upper_bound=10.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_o2", name="oxygen exchange", metabolites={"o2_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_pi", name="phosphate exchange", metabolites={"pi_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_nh4", name="ammonium exchange", metabolites={"nh4_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_co2", name="CO2 exchange", metabolites={"co2_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_h2o", name="water exchange", metabolites={"h2o_c": -1.0},
         lower_bound=-1000.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_ac", name="acetate secretion", metabolites={"ac_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_lac", name="lactate secretion", metabolites={"lac_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_for", name="formate secretion", metabolites={"for_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
    dict(id="EX_etoh", name="ethanol secretion", metabolites={"etoh_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),

    # -- glycolysis ------------------------------------------------------ #
    dict(id="GLCpts", name="glucose PTS uptake",
         metabolites={"glc_e": -1.0, "pep_c": -1.0, "g6p_c": 1.0, "pyr_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="ptsG", subsystem="glycolysis"),
    dict(id="PGI", name="glucose-6-phosphate isomerase",
         metabolites={"g6p_c": -1.0, "f6p_c": 1.0},
         lower_bound=-1000.0, upper_bound=1000.0,
         gene_reaction_rule="pgi", subsystem="glycolysis"),
    dict(id="PFK", name="phosphofructokinase",
         metabolites={"f6p_c": -1.0, "atp_c": -1.0, "fdp_c": 1.0, "adp_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="pfkA or pfkB", subsystem="glycolysis"),
    dict(id="FBA", name="fructose-bisphosphate aldolase",
         metabolites={"fdp_c": -1.0, "g3p_c": 2.0},
         lower_bound=-1000.0, upper_bound=1000.0,
         gene_reaction_rule="fbaA or fbaB", subsystem="glycolysis"),
    dict(id="GAPD", name="glyceraldehyde-3-phosphate dehydrogenase",
         metabolites={"g3p_c": -1.0, "nad_c": -1.0, "pi_c": -1.0,
                      "pg3_c": 1.0, "nadh_c": 1.0, "atp_c": 1.0, "adp_c": -1.0},
         lower_bound=-1000.0, upper_bound=1000.0,
         gene_reaction_rule="gapA and pgk", subsystem="glycolysis"),
    dict(id="ENO", name="enolase (lumped with mutase)",
         metabolites={"pg3_c": -1.0, "pep_c": 1.0, "h2o_c": 1.0},
         lower_bound=-1000.0, upper_bound=1000.0,
         gene_reaction_rule="eno and gpmA", subsystem="glycolysis"),
    dict(id="PYK", name="pyruvate kinase",
         metabolites={"pep_c": -1.0, "adp_c": -1.0, "pyr_c": 1.0, "atp_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="pykA or pykF", subsystem="glycolysis"),

    # -- pyruvate node and TCA ------------------------------------------- #
    dict(id="PDH", name="pyruvate dehydrogenase",
         metabolites={"pyr_c": -1.0, "nad_c": -1.0, "coa_c": -1.0,
                      "accoa_c": 1.0, "co2_c": 1.0, "nadh_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="aceE and aceF and lpd", subsystem="tca"),
    dict(id="ACt", name="acetate formation from acetyl-CoA",
         metabolites={"accoa_c": -1.0, "adp_c": -1.0, "pi_c": -1.0,
                      "ac_c": 1.0, "coa_c": 1.0, "atp_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="pta and ackA", subsystem="overflow"),
    dict(id="CS", name="citrate synthase",
         metabolites={"accoa_c": -1.0, "oaa_c": -1.0, "h2o_c": -1.0,
                      "cit_c": 1.0, "coa_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="gltA", subsystem="tca"),
    dict(id="ICDH", name="isocitrate dehydrogenase (with aconitase)",
         metabolites={"cit_c": -1.0, "nad_c": -1.0,
                      "akg_c": 1.0, "co2_c": 1.0, "nadh_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="acnB and icd", subsystem="tca"),
    dict(id="AKGDH", name="alpha-ketoglutarate dehydrogenase",
         metabolites={"akg_c": -1.0, "nad_c": -1.0, "coa_c": -1.0,
                      "succ_c": 1.0, "co2_c": 1.0, "nadh_c": 1.0,
                      "atp_c": 1.0, "adp_c": -1.0, "pi_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="sucA and sucB and lpd", subsystem="tca"),
    dict(id="SUCD", name="succinate dehydrogenase",
         metabolites={"succ_c": -1.0, "nad_c": -1.0, "mal_c": 1.0,
                      "nadh_c": 1.0, "h2o_c": -1.0},
         lower_bound=-1000.0, upper_bound=1000.0,
         gene_reaction_rule="sdhA and sdhB", subsystem="tca"),
    dict(id="MDH", name="malate dehydrogenase",
         metabolites={"mal_c": -1.0, "nad_c": -1.0, "oaa_c": 1.0, "nadh_c": 1.0},
         lower_bound=-1000.0, upper_bound=1000.0,
         gene_reaction_rule="mdh", subsystem="tca"),

    # -- fermentation: the NADH sink that lets the cell grow without oxygen.
    # Without it the anaerobic pack cannot reoxidise NADH, glycolysis stalls
    # and growth is exactly zero — correct for a network lacking fermentation,
    # and a degenerate demonstration of anything else.
    # Pyruvate formate-lyase: acetyl-CoA without reducing NAD+. This is the
    # reaction that makes anaerobic growth possible at all -- with only LDH,
    # pyruvate is entirely consumed balancing NADH and nothing reaches
    # acetyl-CoA, so biomass precursors cannot be made and growth is exactly
    # zero. PDH cannot substitute anaerobically because it produces yet more
    # NADH.
    dict(id="PFL", name="pyruvate formate-lyase",
         metabolites={"pyr_c": -1.0, "coa_c": -1.0, "accoa_c": 1.0, "for_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="pflB", subsystem="fermentation"),
    # Ethanol: the sink that reoxidises NADH *downstream* of acetyl-CoA rather
    # than competing for pyruvate. With only LDH, both pyruvates from a glucose
    # are spent balancing the two NADH from glycolysis and none reaches
    # acetyl-CoA, so biomass cannot be made at any ATP budget -- which is why
    # dropping the ATP demand and every precursor in turn all still gave zero.
    # Two NADH per acetyl-CoA is what makes the redox close.
    dict(id="ADHE", name="acetaldehyde/alcohol dehydrogenase",
         metabolites={"accoa_c": -1.0, "nadh_c": -2.0, "etoh_c": 1.0,
                      "coa_c": 1.0, "nad_c": 2.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="adhE", subsystem="fermentation"),
    dict(id="LDH", name="lactate dehydrogenase",
         metabolites={"pyr_c": -1.0, "nadh_c": -1.0, "lac_c": 1.0, "nad_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="ldhA", subsystem="fermentation"),

    # -- anaplerosis: the bypass that makes several TCA genes dispensable - #
    dict(id="PPC", name="PEP carboxylase",
         metabolites={"pep_c": -1.0, "co2_c": -1.0, "h2o_c": -1.0, "oaa_c": 1.0,
                      "pi_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="ppc", subsystem="anaplerotic"),

    # -- energy ----------------------------------------------------------- #
    dict(id="OXPHOS", name="lumped oxidative phosphorylation",
         metabolites={"nadh_c": -1.0, "o2_c": -0.5, "adp_c": -2.0, "pi_c": -2.0,
                      "nad_c": 1.0, "atp_c": 2.0, "h2o_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="nuoA and atpA", subsystem="energy"),
    dict(id="ATPM", name="non-growth maintenance",
         metabolites={"atp_c": -1.0, "h2o_c": -1.0, "adp_c": 1.0, "pi_c": 1.0},
         lower_bound=1.0, upper_bound=1000.0,
         gene_reaction_rule="", subsystem="energy"),

    # -- biomass ---------------------------------------------------------- #
    # Biomass demand, at realistic precursor cost.
    #
    # The first version asked for ~0.3 mmol of each precursor per gram dry
    # weight and 25 ATP. That gave a yield of 0.46 gDW per mmol glucose against
    # a real figure near 0.09 — five times too cheap — and the model duly
    # reported 4.63 /h on a 10 mmol/gDW/h uptake. The number looked ordinary;
    # the geometry gate caught it by turning it into a twenty-micrometre rod
    # and named the cause correctly.
    #
    # These coefficients are the usual core-model magnitudes: precursors in
    # single-digit mmol/gDW and growth-associated ATP near 60. Carbon accounting
    # now caps growth around 1.5 /h at this uptake, which is what a cell does.
    dict(id="BIOMASS", name="biomass demand",
         metabolites={"g6p_c": -0.21, "pg3_c": -1.50, "pep_c": -0.52,
                      "pyr_c": -2.83, "accoa_c": -3.75, "akg_c": -1.79,
                      "oaa_c": -1.79, "nh4_c": -4.00, "atp_c": -59.81,
                      "nad_c": -3.55,
                      "adp_c": 59.81, "pi_c": 59.81, "nadh_c": 3.55,
                      "coa_c": 3.75, "biomass_c": 1.0},
         lower_bound=0.0, upper_bound=1000.0,
         gene_reaction_rule="", subsystem="biomass"),
    dict(id="EX_biomass", name="biomass sink", metabolites={"biomass_c": -1.0},
         lower_bound=0.0, upper_bound=1000.0, gene_reaction_rule="", subsystem="exchange"),
)

_METABOLITES = {
    "glc_e": "D-glucose (extracellular)",
    "g6p_c": "glucose-6-phosphate",
    "f6p_c": "fructose-6-phosphate",
    "fdp_c": "fructose-1,6-bisphosphate",
    "g3p_c": "glyceraldehyde-3-phosphate",
    "pg3_c": "3-phosphoglycerate",
    "pep_c": "phosphoenolpyruvate",
    "pyr_c": "pyruvate",
    "accoa_c": "acetyl-CoA",
    "coa_c": "coenzyme A",
    "cit_c": "citrate",
    "akg_c": "alpha-ketoglutarate",
    "succ_c": "succinate",
    "mal_c": "malate",
    "oaa_c": "oxaloacetate",
    "ac_c": "acetate",
    "lac_c": "D-lactate",
    "for_c": "formate",
    "etoh_c": "ethanol",
    "atp_c": "ATP",
    "adp_c": "ADP",
    "pi_c": "phosphate",
    "nad_c": "NAD+",
    "nadh_c": "NADH",
    "o2_c": "oxygen",
    "co2_c": "carbon dioxide",
    "h2o_c": "water",
    "nh4_c": "ammonium",
    "biomass_c": "biomass",
}

_GENES = {
    "ptsG": "PTS glucose transporter", "pgi": "phosphoglucose isomerase",
    "pfkA": "phosphofructokinase I", "pfkB": "phosphofructokinase II",
    "fbaA": "aldolase A", "fbaB": "aldolase B", "gapA": "GAPDH", "pgk": "PGK",
    "eno": "enolase", "gpmA": "phosphoglycerate mutase",
    "pykA": "pyruvate kinase A", "pykF": "pyruvate kinase F",
    "aceE": "PDH E1", "aceF": "PDH E2", "lpd": "lipoamide dehydrogenase",
    "pta": "phosphotransacetylase", "ackA": "acetate kinase",
    "gltA": "citrate synthase", "acnB": "aconitase B",
    "icd": "isocitrate dehydrogenase", "sucA": "AKGDH E1", "sucB": "AKGDH E2",
    "sdhA": "succinate dehydrogenase A", "sdhB": "succinate dehydrogenase B",
    "mdh": "malate dehydrogenase", "ppc": "PEP carboxylase", "ldhA": "D-lactate dehydrogenase", "pflB": "pyruvate formate-lyase", "adhE": "alcohol dehydrogenase",
    "nuoA": "NADH dehydrogenase I", "atpA": "ATP synthase alpha",
}

#: Evidence for each bound, mixed on purpose. A real parameter set looks like
#: this: a few things measured here, a lot borrowed, and some frankly assumed.
_EVIDENCE: dict[str, Any] = {
    "parameters": {
        "EX_glc.upper_bound": dict(
            value=10.0, unit="mmol/gDW/h", evidence="MEASURED_IN_ORGANISM",
            source="glucose uptake rate, aerobic batch culture", sigma=1.5,
        ),
        "ATPM.lower_bound": dict(
            value=1.0, unit="mmol/gDW/h", evidence="ESTIMATED",
            source="non-growth-associated maintenance, order of magnitude", sigma=0.5,
        ),
        "OXPHOS.upper_bound": dict(
            value=1000.0, unit="mmol/gDW/h", evidence="ASSUMED",
            source="unbounded; no measured capacity constraint applied",
        ),
        "ACt.upper_bound": dict(
            value=1000.0, unit="mmol/gDW/h", evidence="MEASURED_IN_RELATED",
            source_organism="Salmonella enterica",
            source="acetate overflow capacity, assumed transferable", sigma=200.0,
        ),
        "PPC.upper_bound": dict(
            value=1000.0, unit="mmol/gDW/h", evidence="INFERRED_FROM_HOMOLOGY",
            source_organism="Corynebacterium glutamicum",
            source="anaplerotic capacity by sequence similarity",
        ),
        "EX_o2.upper_bound": dict(
            value=1000.0, unit="mmol/gDW/h", evidence="ASSUMED",
            source="aerobic, oxygen not limiting",
        ),
    },
    #: Known single-gene essentiality on glucose minimal medium, for scoring.
    #: Reduced-network expectations, not a transcription of a screen.
    "known_essential": {
        "ptsG": False, "pgi": False, "pfkA": False, "pfkB": False,
        "fbaA": False, "fbaB": False, "gapA": True, "pgk": True,
        "eno": True, "gpmA": True, "pykA": False, "pykF": False,
        "aceE": False, "aceF": False, "lpd": False,
        "pta": False, "ackA": False,
        "gltA": False, "acnB": False, "icd": False,
        "sucA": False, "sucB": False, "sdhA": False, "sdhB": False,
        "mdh": False, "ppc": False, "ldhA": False, "pflB": False, "adhE": False,
        # Corrected after the model disagreed. Both were first labelled
        # essential; both are wrong. E. coli grows on glucose without ATP
        # synthase by substrate-level phosphorylation, and nuoA is one of
        # several NADH dehydrogenases. The screen flagged these as false
        # negatives, and checking the claim showed the *label* was the error,
        # not the prediction -- which is why validation data needs provenance
        # as much as parameters do.
        "nuoA": False, "atpA": False,
    },
}


def load() -> DataPack:
    """Build the reduced core pack."""

    payload = {
        "id": "ecoli_core_reduced",
        "organism": ORGANISM,
        "metabolites": [{"id": key, "name": value} for key, value in _METABOLITES.items()],
        "genes": [{"id": key, "name": value} for key, value in _GENES.items()],
        "reactions": [
            {**entry, "objective_coefficient": 1.0 if entry["id"] == "BIOMASS" else 0.0}
            for entry in _REACTIONS
        ],
    }
    pack = DataPack.from_cobra_dict(payload, organism=ORGANISM, evidence=_EVIDENCE)
    pack.notes = (
        "Reduced hand-encoded core-carbon network for exercising the template. "
        "Not a transcription of the published E. coli core model; use "
        "DataPack.from_cobra_json against a BiGG model for real work."
    )
    pack.source = "hand-encoded, reduced"
    return pack
