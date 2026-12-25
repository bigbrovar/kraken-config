# The three workers on pve2 are gone (2026-12-25)

## What
krakenvm01 to 03 were deleted from the cluster (`kubectl delete node`), at the owner's request. They had joined on
2026-12-24 to give pve2 some load. In this repo only two comments change, in
`infrastructure/kube-prometheus-stack/application.yaml`. The node selector there stays: it is right either way.

## Why
kraken-master-2, also a VM on pve2, froze on 2026-12-24 at 16:52 WAT. Its kernel logged single-bit memory errors, and
krakenvm01 crashed soon after. pve2's memory is the main suspect. It has not been tested yet.

## kraken-master-2 stays a master and nothing else
- The taint `node-role.kubernetes.io/master=true:NoSchedule` keeps apps off. No app in the cluster tolerates it. Four
  system agents do and belong there: kube-vip, the MetalLB speaker, alloy and node-exporter.
- New label `node.kubernetes.io/exclude-from-external-load-balancers=true`: MetalLB does not announce an app's address
  from this node. Set with kubectl, so set it again if the node is rebuilt.
- kube-vip can still move the API address there if the other masters are lost.

Never give an app a toleration for that taint.
