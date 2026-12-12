#!/usr/bin/env wolframscript

(* Native renderer from the Wolfram Function Repository, version 6.0.1.
   https://resources.wolframcloud.com/FunctionRepository/resources/WolframModelPlot/ *)

fail[message_] := (Print[message]; Exit[1]);

arguments = Rest[$ScriptCommandLine];
If[! MemberQ[{2, 3}, Length[arguments]],
  fail["Usage: wolframscript -script tools/wolfram_hypergraph.wls graph.json output.svg [max-edges]"]
];
{input, output} = Take[arguments, 2];
If[! FileExistsQ[input] || DirectoryQ[input], fail["Input must be a local graph JSON file."]];
format = ToUpperCase[FileExtension[output]];
If[! MemberQ[{"SVG", "PNG", "PDF", "WXF"}, format], fail["Choose an SVG, PNG, PDF, or WXF output file."]];

scope = Quiet[Import[input, "RawJSON"]];
If[! AssociationQ[scope], fail["Could not read the graph JSON."]];
words = Lookup[scope, "words", None];
edges = Lookup[scope, "edges", None];
If[! MatchQ[words, {{_String, _Integer} ..}] || ! ListQ[edges],
  fail["Expected word rows [word, count] and edge rows [[word indices], count, folio count]."]
];
validEdgeQ[row_] := MatchQ[row, {{_Integer ..}, _Integer, _Integer}] &&
  Min[First[row]] >= 0 && Max[First[row]] < Length[words] && row[[2]] > 0;
If[! AllTrue[edges, validEdgeQ], fail["The graph contains invalid hyperedges or word indices."]];

locations = Lookup[scope, "positions", Missing["NotAvailable"]];
If[! MissingQ[locations] && (Length[locations] != 2 Length[words] ||
    ! VectorQ[locations, IntegerQ[#] || Head[#] === Real &]),
  fail["Positions must contain a finite x and y for every word."]
];
If[format === "WXF",
  If[Length[arguments] != 2, fail["WXF export always preserves the full graph. Omit the edge limit."]];
  If[Export[output, scope, "WXF"] === $Failed, fail["Could not export the WXF data."]];
  Print["Exported ", Length[words], " words and ", Length[edges], " hyperedges to ", output];
  Exit[0]
];

If[Length[arguments] == 3,
  If[! StringMatchQ[Last[arguments], RegularExpression["[1-9][0-9]*"]],
    fail["The optional edge limit must be a positive integer."]
  ];
  rows = Take[edges, UpTo[FromDigits[Last[arguments]]]],
  rows = edges
];
members = First /@ rows;
included = Union[Flatten[members]];
allVertices = Range[0, Length[words] - 1];
If[Length[rows] < Length[edges],
  vertices = included,
  vertices = allVertices
];
(* The renderer discovers vertices from edges. Invisible singleton rows retain isolates. *)
isolated = List /@ Complement[vertices, included];
ordered = TrueQ[Lookup[scope, "ordered", False]];
mesh = ordered && Length[rows] > 30;
vertexCoordinates = If[MissingQ[locations], {},
  With[{points = ({#[[1]], -#[[2]]} &) /@ Partition[locations, 2][[vertices + 1]]},
    Thread[vertices -> N[points Sqrt[Length[vertices]] / Max[1, Max[Abs[Flatten[points]]]]]]
  ]
];

adjacentRules[row_] := With[{count = row[[2]]}, (# -> count) & /@ Partition[First[row], 2, 1]];
(* The directed wireframe has one line per distinct adjacent pair. Full sequences remain in rows. *)
plotRows = If[mesh,
  {First[#], Last[#], 0} & /@ Normal[Merge[Catenate[adjacentRules /@ rows], Total]],
  rows
];

maxCount = Max[Join[{1}, #[[2]] & /@ plotRows]];
countScale[count_] := N[Log[1 + count] / Log[1 + maxCount]];
edgeColor = RGBColor[0.56, 0.66, 0.9];
polygonColor = RGBColor[0.53, 0.55, 0.92];
vertexColor = RGBColor[0.48, 0.83, 0.96];
background = RGBColor[0.09, 0.08, 0.15];
lineStyle[row_] := If[ordered || Length[First[row]] <= 2,
  With[{weight = countScale[row[[2]]]},
    If[mesh,
      Directive[edgeColor, Opacity[0.028 + 0.15 weight], AbsoluteThickness[0.13 + 0.32 weight]],
      Directive[edgeColor, Opacity[0.12 + 0.58 weight], AbsoluteThickness[0.4 + 1.9 weight]]
    ]
  ], Transparent
];
polygonStyle[row_] := If[Length[First[row]] > 2,
  With[{weight = countScale[row[[2]]]},
    Directive[polygonColor, Opacity[0.03 + 0.21 weight],
      EdgeForm[Directive[edgeColor, Opacity[0.1 + 0.45 weight], AbsoluteThickness[0.35 + 1.3 weight]]]]
  ], Transparent
];
isolateStyles = ConstantArray[Transparent, Length[isolated]];
labels = If[Length[vertices] <= 36,
  Thread[vertices -> (Style[#, 12, White] & /@ words[[vertices + 1, 1]])], None
];
edition = Lookup[scope, "edition", "Voynich manuscript"];
heading = Style[Column[{
  Style[edition <> " · Voynich hypergraph", 18, Bold],
  Row[{Length[vertices], " words · ", Length[rows], If[Length[rows] < Length[edges], " of " <> ToString[Length[edges]], ""], " hyperedges"}],
  If[mesh, Row[{Length[plotRows], " distinct adjacent pairs"}], Nothing],
  "Brighter, heavier edges indicate more occurrences."
}], 12, White];

render = ResourceFunction["WolframModelPlot", ResourceVersion -> "6.0.1"];
plot = BlockRandom[
  SeedRandom[408];
  render[Join[First /@ plotRows, isolated],
    "HyperedgeRendering" -> If[mesh, "Subgraphs", "Polygons"],
    "ArrowheadLength" -> If[ordered && ! mesh, Automatic, 0], VertexStyle -> vertexColor,
    EdgeStyle -> Join[lineStyle /@ plotRows, isolateStyles],
    "EdgePolygonStyle" -> Join[polygonStyle /@ plotRows, isolateStyles],
    VertexLabels -> labels, VertexCoordinates -> vertexCoordinates,
    VertexSize -> If[vertexCoordinates === {}, Clip[0.35 / Sqrt[Length[vertices]], {0.004, 0.06}], 0.06],
    ImageSize -> 1800, Background -> background
  ]
];
If[Head[plot] =!= Graphics, fail["WolframModelPlot did not return a graphic. Check access to the Wolfram Function Repository."]];
plot = Show[plot, PlotLabel -> heading, Background -> background];
If[Export[output, plot, format] === $Failed, fail["Could not export the plot."]];
Print["Rendered ", Length[vertices], " words and ", Length[rows], " hyperedges to ", output];
